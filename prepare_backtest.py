import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
import time
import os
import json
from strategy import CoinbaseBTCStrategy  # Assuming you've saved the class in this file

def fetch_historical_data_for_period(strategy, start_date, end_date, granularity="SIX_HOUR"):
    """Fetch historical data for a specific time period using the CoinbaseBTCStrategy class"""
    # Convert string dates to datetime objects
    start = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    
    # Calculate time difference in seconds
    if granularity == "SIX_HOUR":
        interval_seconds = 6 * 60 * 60
    elif granularity == "ONE_DAY":
        interval_seconds = 24 * 60 * 60
    else:
        raise ValueError(f"Unsupported granularity: {granularity}")
    
    # Calculate number of candles needed
    time_diff = (end - start).total_seconds()
    num_candles = int(time_diff / interval_seconds) + 1
    
    # Fetch data in chunks due to API limitations
    max_candles = strategy.RATE_LIMITS['ohlcv']
    all_data = []
    
    current_end = end
    remaining_candles = num_candles
    
    while remaining_candles > 0:
        # Calculate how many candles to fetch in this request
        candles_to_fetch = min(remaining_candles, max_candles)
        
        # Calculate start time for this chunk
        current_start = current_end - timedelta(seconds=interval_seconds * candles_to_fetch)
        
        print(f"Fetching {candles_to_fetch} candles from {current_start.strftime('%Y-%m-%d %H:%M')} to {current_end.strftime('%Y-%m-%d %H:%M')}")
        
        # Set up request parameters
        end_time_unix = int(current_end.timestamp())
        start_time_unix = int(current_start.timestamp())
        
        params = f"?start={start_time_unix}&end={end_time_unix}&granularity={granularity}"
        endpoint = f"/api/v3/brokerage/products/BTC-USD/candles{params}"
        
        try:
            response = strategy.make_request("GET", endpoint)
            
            if not response or "candles" not in response:
                print(f"Failed to fetch data for period {current_start} to {current_end}")
                # Move to the next chunk even if this one failed
                current_end = current_start
                remaining_candles -= candles_to_fetch
                continue
            
            # Process the data
            chunk_data = response["candles"]
            chunk_df = pd.DataFrame(chunk_data, columns=['start', 'low', 'high', 'open', 'close', 'volume'])
            chunk_df['start'] = pd.to_numeric(chunk_df['start'], errors='coerce')
            chunk_df['time'] = pd.to_datetime(chunk_df['start'], unit='s')
            
            # Add to our collection
            all_data.append(chunk_df)
            
        except Exception as e:
            print(f"Error fetching data: {e}")
        
        # Update for next iteration
        current_end = current_start
        remaining_candles -= candles_to_fetch
        
        # Respect API rate limits with a small delay
        time.sleep(1)
    
    # Combine all chunks and sort by time
    if all_data:
        combined_df = pd.concat(all_data)
        combined_df = combined_df.sort_values('start')
        combined_df = combined_df.reset_index(drop=True)
        return combined_df
    else:
        return pd.DataFrame()

def prepare_backtest_data(strategy, periods=None, use_cached=True, cache_dir="backtest_data"):
    """
    Prepare historical data for backtesting
    
    Args:
        strategy: Instance of CoinbaseBTCStrategy
        periods: Dictionary of time periods to fetch data for
        use_cached: Whether to use cached data if available
        cache_dir: Directory to store cached data
    
    Returns:
        Dictionary of DataFrames with prepared data for each period
    """
    if periods is None:
        periods = {
            'bear_market': ('2018-01-01', '2020-01-01'),
            'parabolic_rally': ('2021-01-01', '2021-12-31'),
            'crash': ('2022-01-01', '2022-12-31'),
            'recovery': ('2023-01-01', '2023-12-31')
        }
    
    # Create cache directory if it doesn't exist
    if not os.path.exists(cache_dir):
        os.makedirs(cache_dir)
    
    prepared_data = {}
    
    for period_name, (start_date, end_date) in periods.items():
        cache_file = f"{cache_dir}/btc_data_{start_date}_to_{end_date}_prepared.csv"
        
        # Check if cached data exists and we want to use it
        if use_cached and os.path.exists(cache_file):
            print(f"Loading cached data for {period_name} ({start_date} to {end_date})...")
            df = pd.read_csv(cache_file)
            
            # Convert time column back to datetime
            df['time'] = pd.to_datetime(df['time'])
            
            prepared_data[period_name] = df
            continue
        
        print(f"Fetching data for {period_name} ({start_date} to {end_date})...")
        
        try:
            # Fetch historical data
            df = fetch_historical_data_for_period(strategy, start_date, end_date)
            
            if df.empty:
                print(f"No data returned for {period_name}")
                continue
            
            # Convert string columns to numeric
            for col in ['open', 'high', 'low', 'close', 'volume']:
                df[col] = pd.to_numeric(df[col], errors='coerce')
            
            # Calculate indicators
            df = strategy.calculate_indicators(df)
            
            # Calculate ATR for position sizing
            df['atr'] = strategy.calculate_atr(df)
            
            # Generate signals for each candle
            signals = []
            for i in range(1, len(df)):
                # Create a temporary DataFrame with data up to this point
                temp_df = df.iloc[:i+1].copy()
                
                # Generate signal based on data available at this point
                if i < max(strategy.ema_window) + 5:  # Not enough data for reliable signals
                    signals.append('hold')
                else:
                    # Check for buy signal
                    latest = temp_df.iloc[-1]
                    prev = temp_df.iloc[-2]
                    
                    # Entry conditions
                    entry_signal = (
                        (latest['ema50'] > latest['ema200']) and
                        (prev['ema50'] <= prev['ema200']) and  # Fresh crossover
                        (45 < latest['rsi'] < 65) and
                        (latest['volume'] > 1.2 * temp_df['volume'].rolling(20).mean().iloc[-1])
                    )
                    
                    # Exit conditions
                    exit_signal = (
                        (latest['close'] < latest['ema200']) or
                        (latest['rsi'] > 70)
                    )
                    
                    signals.append('buy' if entry_signal else 'sell' if exit_signal else 'hold')
            
            # Add initial 'hold' for the first candle
            signals = ['hold'] + signals
            df['signal'] = signals
            
            # Cache the prepared data
            df.to_csv(cache_file, index=False)
            
            prepared_data[period_name] = df
            
            print(f"Prepared {len(df)} candles for {period_name}")
            
            # Add a delay between periods to respect API rate limits
            time.sleep(2)
            
        except Exception as e:
            print(f"Error preparing data for {period_name}: {e}")
    
    return prepared_data

def run_backtest(prepared_data, initial_capital=10000.0):
    """
    Run a backtest on the prepared data
    
    Args:
        prepared_data: Dictionary of DataFrames with prepared data for each period
        initial_capital: Initial capital in USD
    
    Returns:
        Dictionary of backtest results for each period
    """
    results = {}
    
    for period_name, df in prepared_data.items():
        print(f"\nRunning backtest for {period_name}...")
        
        # Initialize backtest variables
        capital = initial_capital
        btc_balance = 0.0
        trades = []
        positions = []
        
        # Loop through each candle
        for i in range(1, len(df)):
            current_row = df.iloc[i]
            prev_row = df.iloc[i-1]
            
            # Get the signal
            signal = current_row['signal']
            
            # Current price
            price = float(current_row['close'])
            
            # Handle buy signal
            if signal == 'buy' and capital > 0:
                # Calculate position size based on risk
                risk_amount = capital * 0.015  # 1.5% risk
                stop_loss = price - (1.5 * current_row['atr'])
                risk_per_btc = price - stop_loss
                
                # Calculate position size
                position_size = risk_amount / risk_per_btc
                position_value = position_size * price
                
                # Check if we have enough capital
                if position_value > capital:
                    position_size = capital / price
                    position_value = capital
                
                # Calculate fees (0.5% for simplicity)
                fees = position_value * 0.005
                
                # Update balances
                btc_balance += position_size
                capital -= (position_value + fees)
                
                # Record trade
                trades.append({
                    'time': current_row['time'],
                    'type': 'buy',
                    'price': price,
                    'size': position_size,
                    'value': position_value,
                    'fees': fees,
                    'stop_loss': stop_loss,
                    'capital_after': capital,
                    'btc_after': btc_balance
                })
                
                # Record position
                positions.append({
                    'entry_time': current_row['time'],
                    'entry_price': price,
                    'size': position_size,
                    'stop_loss': stop_loss,
                    'status': 'open'
                })
                
                print(f"BUY: {position_size:.8f} BTC at ${price:.2f}, Stop Loss: ${stop_loss:.2f}")
            
            # Handle sell signal or stop loss
            elif (signal == 'sell' or price < stop_loss) and btc_balance > 0:
                # Calculate position value
                position_value = btc_balance * price
                
                # Calculate fees (0.5% for simplicity)
                fees = position_value * 0.005
                
                # Update balances
                capital += (position_value - fees)
                
                # Record trade
                trades.append({
                    'time': current_row['time'],
                    'type': 'sell',
                    'price': price,
                    'size': btc_balance,
                    'value': position_value,
                    'fees': fees,
                    'capital_after': capital,
                    'btc_after': 0
                })
                
                # Update position status
                for pos in positions:
                    if pos['status'] == 'open':
                        pos['status'] = 'closed'
                        pos['exit_time'] = current_row['time']
                        pos['exit_price'] = price
                        pos['profit_loss'] = (price - pos['entry_price']) * pos['size']
                        pos['profit_loss_pct'] = (price / pos['entry_price'] - 1) * 100
                
                print(f"SELL: {btc_balance:.8f} BTC at ${price:.2f}")
                btc_balance = 0
            
            # Check for stop loss hits for open positions
            for pos in positions:
                if pos['status'] == 'open' and price < pos['stop_loss']:
                    # Calculate position value at stop loss
                    position_value = pos['size'] * pos['stop_loss']
                    
                    # Calculate fees (0.5% for simplicity)
                    fees = position_value * 0.005
                    
                    # Update balances
                    capital += (position_value - fees)
                    btc_balance -= pos['size']
                    
                    # Record trade
                    trades.append({
                        'time': current_row['time'],
                        'type': 'stop_loss',
                        'price': pos['stop_loss'],
                        'size': pos['size'],
                        'value': position_value,
                        'fees': fees,
                        'capital_after': capital,
                        'btc_after': btc_balance
                    })
                    
                    # Update position status
                    pos['status'] = 'stopped'
                    pos['exit_time'] = current_row['time']
                    pos['exit_price'] = pos['stop_loss']
                    pos['profit_loss'] = (pos['stop_loss'] - pos['entry_price']) * pos['size']
                    pos['profit_loss_pct'] = (pos['stop_loss'] / pos['entry_price'] - 1) * 100
                    
                    print(f"STOP LOSS: {pos['size']:.8f} BTC at ${pos['stop_loss']:.2f}")
        
        # Close any remaining positions at the last price
        if btc_balance > 0:
            last_price = float(df.iloc[-1]['close'])
            position_value = btc_balance * last_price
            fees = position_value * 0.005
            capital += (position_value - fees)
            
            # Record trade
            trades.append({
                'time': df.iloc[-1]['time'],
                'type': 'final_close',
                'price': last_price,
                'size': btc_balance,
                'value': position_value,
                'fees': fees,
                'capital_after': capital,
                'btc_after': 0
            })
            
            # Update position status
            for pos in positions:
                if pos['status'] == 'open':
                    pos['status'] = 'closed'
                    pos['exit_time'] = df.iloc[-1]['time']
                    pos['exit_price'] = last_price
                    pos['profit_loss'] = (last_price - pos['entry_price']) * pos['size']
                    pos['profit_loss_pct'] = (last_price / pos['entry_price'] - 1) * 100
            
            btc_balance = 0
        
        # Calculate performance metrics
        total_trades = len(trades)
        winning_trades = sum(1 for pos in positions if pos.get('profit_loss', 0) > 0)
        losing_trades = sum(1 for pos in positions if pos.get('profit_loss', 0) <= 0)
        win_rate = winning_trades / total_trades if total_trades > 0 else 0
        
        total_profit_loss = sum(pos.get('profit_loss', 0) for pos in positions)
        total_fees = sum(trade.get('fees', 0) for trade in trades)
        
        final_capital = capital
        roi = (final_capital / initial_capital - 1) * 100
        
        # Store results
        results[period_name] = {
            'initial_capital': initial_capital,
            'final_capital': final_capital,
            'roi': roi,
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': win_rate,
            'total_profit_loss': total_profit_loss,
            'total_fees': total_fees,
            'trades': trades,
            'positions': positions
        }
        
        print(f"\nBacktest Results for {period_name}:")
        print(f"Initial Capital: ${initial_capital:.2f}")
        print(f"Final Capital: ${final_capital:.2f}")
        print(f"ROI: {roi:.2f}%")
        print(f"Total Trades: {total_trades}")
        print(f"Win Rate: {win_rate:.2f}%")
        print(f"Total Profit/Loss: ${total_profit_loss:.2f}")
        print(f"Total Fees: ${total_fees:.2f}")
    
    return results

def save_backtest_results(results, output_dir="backtest_results"):
    """Save backtest results to files"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    # Save summary results
    summary = {}
    for period_name, result in results.items():
        summary[period_name] = {
            'initial_capital': result['initial_capital'],
            'final_capital': result['final_capital'],
            'roi': result['roi'],
            'total_trades': result['total_trades'],
            'win_rate': result['win_rate'],
            'total_profit_loss': result['total_profit_loss'],
            'total_fees': result['total_fees']
        }
    
    with open(f"{output_dir}/summary.json", 'w') as f:
        json.dump(summary, f, indent=4)
    
    # Save detailed results for each period
    for period_name, result in results.items():
        # Save trades
        trades_df = pd.DataFrame(result['trades'])
        trades_df.to_csv(f"{output_dir}/{period_name}_trades.csv", index=False)
        
        # Save positions
        positions_df = pd.DataFrame(result['positions'])
        positions_df.to_csv(f"{output_dir}/{period_name}_positions.csv", index=False)
    
    print(f"Backtest results saved to {output_dir}/")

if __name__ == "__main__":
    try:
        # Initialize strategy
        strategy = CoinbaseBTCStrategy()
        
        # Prepare data for backtesting
        print("Preparing data for backtesting...")
        prepared_data = prepare_backtest_data(strategy)
        
        # Run backtest
        print("\nRunning backtest...")
        results = run_backtest(prepared_data)
        
        # Save results
        save_backtest_results(results)
        
    except Exception as e:
        print(f"Error during backtesting: {e}")