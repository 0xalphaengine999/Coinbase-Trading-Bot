import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from datetime import datetime, timedelta
import json
from tqdm import tqdm

class BTCStrategyBacktester:
    def __init__(self, strategy_class):
        self.strategy_class = strategy_class
        self.strategy = strategy_class()
        self.results = {}
        self.metrics = {}
        self.trades = []
        
        # Performance benchmarks
        self.benchmark_outperform_hodl = 0.40  # 40% annualized
        self.benchmark_max_drawdown = 0.35     # 35%
        self.benchmark_win_rate = 0.55         # 55%
        
        # Test periods
        self.test_periods = {

            'bear_market': ('2018-01-01', '2020-01-01'),
            'parabolic_rally': ('2021-01-01', '2021-12-31'),
            'crash': ('2022-01-01', '2022-12-31'),
            'recovery': ('2023-01-01', '2023-12-31')
        }
        
    def fetch_historical_data(self, start_date, end_date, granularity="SIX_HOUR"):
        """
        For backtesting, we'll use a modified version that loads data from a file
        or fetches it once and saves it to avoid API rate limits during testing
        """
        try:
            # Try to load from cache first
            filename = f"btc_data_{start_date}_to_{end_date}_{granularity}.csv"
            df = pd.read_csv(filename)
            df['time'] = pd.to_datetime(df['time'])
            print(f"Loaded data from cache: {filename}")
            return df
        except FileNotFoundError:
            print(f"Fetching historical data from {start_date} to {end_date}")
            
            # Convert dates to datetime objects
            start = datetime.strptime(start_date, "%Y-%m-%d")
            end = datetime.strptime(end_date, "%Y-%m-%d")
            
            # Calculate how many candles we need
            if granularity == "SIX_HOUR":
                candle_seconds = 6 * 60 * 60
            elif granularity == "ONE_DAY":
                candle_seconds = 24 * 60 * 60
            
            total_seconds = (end - start).total_seconds()
            total_candles = int(total_seconds / candle_seconds)
            
            # Fetch data in chunks to respect API limits
            chunk_size = 300  # Max candles per request
            all_data = []
            
            for i in range(0, total_candles, chunk_size):
                chunk_end = end - timedelta(seconds=i * candle_seconds)
                chunk_start = chunk_end - timedelta(seconds=min(chunk_size, total_candles - i) * candle_seconds)
                
                # Use a fresh strategy instance to avoid token expiration
                temp_strategy = self.strategy_class()
                chunk_df = temp_strategy.get_historical_data(
                    granularity=granularity,
                    limit=min(chunk_size, total_candles - i)
                )
                all_data.append(chunk_df)
                
                # Respect rate limits
                import time
                time.sleep(1)
            
            # Combine all chunks
            df = pd.concat(all_data).drop_duplicates().sort_values('time')
            
            # Save to cache
            df.to_csv(filename, index=False)
            return df
            
    def simulate_trades(self, df):
        """Simulate trades based on strategy signals"""
        # Make a copy to avoid modifying the original
        backtest_df = df.copy()
        
        # Calculate indicators
        backtest_df = self.strategy.calculate_indicators(backtest_df)
        # Add columns for tracking
        backtest_df['signal'] = 'hold'
        backtest_df['position'] = 0
        backtest_df['cash'] = 0.0
        backtest_df['btc'] = 0.0
        backtest_df['portfolio_value'] = 0.0
        backtest_df['trade_id'] = np.nan
        
        print(backtest_df)
       
        initial_capital = 100000  # $100,000 USD
        cash = initial_capital
        btc_holdings = 0.0
        in_position = False
        trade_id = 0
        trades = []
        
        # Risk parameters from strategy
        portfolio_risk = self.strategy.portfolio_risk
        # Fee structure
        maker_fee = 0.004  # 0.4%
        
        # For each candle (except the first few that need indicators to be calculated)
        for i in range(max(self.strategy.ema_window[1], self.strategy.rsi_period) + 1, len(backtest_df)):
            # Current candle data
            current = backtest_df.iloc[i]
            prev = backtest_df.iloc[i-1]
            
            # Skip if we have NaN values in indicators
            if pd.isna(current['ema50']) or pd.isna(current['ema200']) or pd.isna(current['rsi']):
                continue
                
            # Calculate ATR for stop loss
            atr = self.strategy.calculate_atr(backtest_df.iloc[:i+1]).iloc[-1]

            signal = 'hold'
            
            # Entry conditions (similar to strategy.generate_signal)
            if not in_position:
                entry_signal = (
                    (current['ema50'] > current['ema200']) and
                    (prev['ema50'] <= prev['ema200']) and  # Fresh crossover
                    (45 < current['rsi'] < 65) and
                    (current['volume'] > 1.2 * backtest_df['volume'].iloc[i-20:i].mean())
                )
                
                if entry_signal:
                    signal = 'buy'
                    
                    # Calculate position size based on risk
                    price = float(current['close'])
                    sl_price = price - (1.5 * atr)
                    risk_amount = portfolio_risk * cash
                    position_size = risk_amount / (price - sl_price)
                    
                    # Calculate cost with fees
                    cost = position_size * price
                    fee = cost * maker_fee
                    total_cost = cost + fee
                    
                    # Check if we have enough cash
                    if total_cost <= cash:
                        # Execute buy
                        btc_holdings = position_size
                        cash -= total_cost
                        in_position = True
                        
                        # Record trade
                        trade_id += 1
                        entry_time = current['time']
                        entry_price = price
                        stop_loss = sl_price
                        take_profit = price + (3 * atr)
                        
                        trades.append({
                            'id': trade_id,
                            'entry_time': entry_time,
                            'entry_price': entry_price,
                            'position_size': position_size,
                            'stop_loss': stop_loss,
                            'take_profit': take_profit,
                            'exit_time': None,
                            'exit_price': None,
                            'exit_reason': None,
                            'profit_loss': None,
                            'profit_loss_pct': None
                        })
                        
                        backtest_df.at[backtest_df.index[i], 'trade_id'] = trade_id
            
            # Exit conditions
            elif in_position:
                price = float(current['close'])
                current_trade = trades[-1]
                
                # Check stop loss
                if price <= current_trade['stop_loss']:
                    signal = 'sell'
                    exit_reason = 'stop_loss'
                
                # Check take profit
                elif price >= current_trade['take_profit']:
                    signal = 'sell'
                    exit_reason = 'take_profit'
                
                # Check trailing stop (optional enhancement)
                # elif price > current_trade['entry_price'] * 1.1:  # 10% profit
                #     new_stop = max(current_trade['stop_loss'], price * 0.95)  # Trail by 5%
                #     trades[-1]['stop_loss'] = new_stop
                
                # Check exit signal from strategy
                elif (current['close'] < current['ema200']) or (current['rsi'] > 70):
                    signal = 'sell'
                    exit_reason = 'signal'
                
                # Execute sell if signal
                if signal == 'sell':
                    # Calculate proceeds with fees
                    proceeds = btc_holdings * price
                    fee = proceeds * maker_fee
                    net_proceeds = proceeds - fee
                    
                    # Update cash and holdings
                    cash += net_proceeds
                    
                    # Calculate profit/loss
                    entry_cost = current_trade['entry_price'] * current_trade['position_size']
                    profit_loss = net_proceeds - entry_cost
                    profit_loss_pct = profit_loss / entry_cost
                    
                    # Update trade record
                    trades[-1].update({
                        'exit_time': current['time'],
                        'exit_price': price,
                        'exit_reason': exit_reason,
                        'profit_loss': profit_loss,
                        'profit_loss_pct': profit_loss_pct
                    })
                    
                    # Reset position
                    btc_holdings = 0.0
                    in_position = False
            
            # Update tracking columns
            backtest_df.at[backtest_df.index[i], 'signal'] = signal
            backtest_df.at[backtest_df.index[i], 'position'] = 1 if in_position else 0
            backtest_df.at[backtest_df.index[i], 'cash'] = cash
            backtest_df.at[backtest_df.index[i], 'btc'] = btc_holdings
            
            # Calculate portfolio value
            portfolio_value = cash + (btc_holdings * float(current['close']))
            backtest_df.at[backtest_df.index[i], 'portfolio_value'] = portfolio_value
        
        # If we're still in a position at the end, close it at the last price
        if in_position:
            last_price = float(backtest_df.iloc[-1]['close'])
            proceeds = btc_holdings * last_price
            fee = proceeds * maker_fee
            net_proceeds = proceeds - fee
            
            cash += net_proceeds
            
            # Calculate profit/loss
            current_trade = trades[-1]
            entry_cost = current_trade['entry_price'] * current_trade['position_size']
            profit_loss = net_proceeds - entry_cost
            profit_loss_pct = profit_loss / entry_cost
            
            # Update trade record
            trades[-1].update({
                'exit_time': backtest_df.iloc[-1]['time'],
                'exit_price': last_price,
                'exit_reason': 'end_of_period',
                'profit_loss': profit_loss,
                'profit_loss_pct': profit_loss_pct
            })
        
        # Calculate final portfolio value
        final_portfolio = cash + (btc_holdings * float(backtest_df.iloc[-1]['close']))
        
        # Calculate HODL performance for comparison
        btc_start_price = float(backtest_df.iloc[max(self.strategy.ema_window[1], self.strategy.rsi_period) + 1]['close'])
        btc_end_price = float(backtest_df.iloc[-1]['close'])
        hodl_return = (btc_end_price / btc_start_price) - 1
        hodl_value = initial_capital * (1 + hodl_return)
        
        # Calculate strategy return
        strategy_return = (final_portfolio / initial_capital) - 1
        
        return backtest_df, trades, {
            'initial_capital': initial_capital,
            'final_portfolio': final_portfolio,
            'strategy_return': strategy_return,
            'hodl_return': hodl_return,
            'hodl_value': hodl_value,
            'outperformance': strategy_return - hodl_return
        }
    
    def calculate_metrics(self, backtest_df, trades):
        """Calculate performance metrics"""
        if not trades:
            return {
                'sharpe_ratio': 0,
                'sortino_ratio': 0,
                'max_drawdown': 0,
                'profit_factor': 0,
                'win_rate': 0,
                'trade_count': 0,
                'avg_profit_per_trade': 0,
                'avg_holding_period': 0
            }
        
        # Calculate daily returns
        backtest_df['daily_return'] = backtest_df['portfolio_value'].pct_change()
        
        # Sharpe Ratio (annualized)
        risk_free_rate = 0.02  # 2% annual risk-free rate
        daily_rf = (1 + risk_free_rate) ** (1/365) - 1
        excess_returns = backtest_df['daily_return'] - daily_rf
        sharpe_ratio = np.sqrt(365) * excess_returns.mean() / excess_returns.std()
        
        # Sortino Ratio (annualized)
        downside_returns = backtest_df['daily_return'].copy()
        downside_returns[downside_returns > 0] = 0
        sortino_ratio = np.sqrt(365) * excess_returns.mean() / downside_returns.std()
        
        # Maximum Drawdown
        backtest_df['cumulative_return'] = (1 + backtest_df['daily_return']).cumprod()
        backtest_df['running_max'] = backtest_df['cumulative_return'].cummax()
        backtest_df['drawdown'] = (backtest_df['cumulative_return'] / backtest_df['running_max']) - 1
        max_drawdown = backtest_df['drawdown'].min()
        
        # Trade statistics
        win_trades = [t for t in trades if t['profit_loss'] > 0]
        loss_trades = [t for t in trades if t['profit_loss'] <= 0]
        
        win_rate = len(win_trades) / len(trades) if trades else 0
        
        total_profit = sum(t['profit_loss'] for t in win_trades)
        total_loss = abs(sum(t['profit_loss'] for t in loss_trades))
        profit_factor = total_profit / total_loss if total_loss > 0 else float('inf')
        
        # Average profit per trade
        avg_profit = sum(t['profit_loss'] for t in trades) / len(trades) if trades else 0
        
        # Average holding period (in days)
        holding_periods = []
        for trade in trades:
            if trade['exit_time'] and trade['entry_time']:
                entry_time = pd.to_datetime(trade['entry_time'])
                exit_time = pd.to_datetime(trade['exit_time'])
                holding_period = (exit_time - entry_time).total_seconds() / (24 * 60 * 60)  # Convert to days
                holding_periods.append(holding_period)
        
        avg_holding_period = sum(holding_periods) / len(holding_periods) if holding_periods else 0
        
        return {
            'sharpe_ratio': sharpe_ratio,
            'sortino_ratio': sortino_ratio,
            'max_drawdown': max_drawdown,
            'profit_factor': profit_factor,
            'win_rate': win_rate,
            'trade_count': len(trades),
            'avg_profit_per_trade': avg_profit,
            'avg_holding_period': avg_holding_period
        }
    
    def run_backtest(self, start_date, end_date, label=None):
        """Run backtest for a specific period"""
        print(f"\nRunning backtest from {start_date} to {end_date}")
        
        # Fetch historical data
        df = self.fetch_historical_data(start_date, end_date)
        
        # print(df)
        # Simulate trades
        backtest_df, trades, results = self.simulate_trades(df)
        
        # Calculate metrics
        metrics = self.calculate_metrics(backtest_df, trades)
        
        # Store results
        period_label = label or f"{start_date}_to_{end_date}"
        self.results[period_label] = results
        self.metrics[period_label] = metrics
        
        # Print summary
        self.print_period_summary(period_label)
        
        return backtest_df, trades, results, metrics
    
    def run_all_periods(self):
        """Run backtests for all defined periods"""
        all_results = {}
        
        for period_name, (start_date, end_date) in self.test_periods.items():
            print(f"\n{'='*50}")
            print(f"Testing period: {period_name} ({start_date} to {end_date})")
            print(f"{'='*50}")
            
            backtest_df, trades, results, metrics = self.run_backtest(start_date, end_date, period_name)
            all_results[period_name] = {
                'backtest_df': backtest_df,
                'trades': trades,
                'results': results,
                'metrics': metrics
            }
        
        # self.print_overall_summary()
        
        return all_results
    
    def print_period_summary(self, period_label):
        """Print summary for a specific period"""
        results = self.results[period_label]
        metrics = self.metrics[period_label]
        
        print(f"\n--- Summary for {period_label} ---")
        print(f"Initial Capital: ${results['initial_capital']:,.2f}")
        print(f"Final Portfolio: ${results['final_portfolio']:,.2f}")
        print(f"Strategy Return: {results['strategy_return']:.2%}")
        print(f"HODL Return: {results['hodl_return']:.2%}")
        print(f"Outperformance: {results['outperformance']:.2%}")
        print("\nKey Metrics:")
        print(f"Sharpe Ratio: {metrics['sharpe_ratio']:.2f}")
        print(f"Sortino Ratio: {metrics['sortino_ratio']:.2f}")
        print(f"Maximum Drawdown: {metrics['max_drawdown']:.2%}")
        print(f"Profit Factor: {metrics['profit_factor']:.2f}")
        print(f"Win Rate: {metrics['win_rate']:.2%}")
        print(f"Number of Trades: {metrics['trade_count']}")
        print(f"Avg Profit per Trade: ${metrics['avg_profit_per_trade']:,.2f}")
        print(f"Avg Holding Period: {metrics['avg_holding_period']:.2f} days")
        
        # Check if period meets benchmarks
        days_in_period = (datetime.strptime(self.test_periods.get(period_label, ('', ''))[1], "%Y-%m-%d") - 
                          datetime.strptime(self.test_periods.get(period_label, ('', ''))[0], "%Y-%m-%d")).days
        years_in_period = days_in_period / 365
        
        annualized_strategy_return = (1 + results['strategy_return']) ** (1 / years_in_period) - 1
        annualized_hodl_return = (1 + results['hodl_return']) ** (1 / years_in_period) - 1
        annualized_outperformance = annualized_strategy_return - annualized_hodl_return
        
        print("\nBenchmark Validation:")
        print(f"Annualized Strategy Return: {annualized_strategy_return:.2%}")
        print(f"Annualized HODL Return: {annualized_hodl_return:.2%}")
        print(f"Annualized Outperformance: {annualized_outperformance:.2%} (Target: ≥{self.benchmark_outperform_hodl:.0%})")
        print(f"Maximum Drawdown: {metrics['max_drawdown']:.2%} (Target: <{self.benchmark_max_drawdown:.0%})")
        print(f"Win Rate: {metrics['win_rate']:.2%} (Target: >{self.benchmark_win_rate:.0%})")
        
        benchmarks_met = (
            annualized_outperformance >= self.benchmark_outperform_hodl and
            abs(metrics['max_drawdown']) < self.benchmark_max_drawdown and
            metrics['win_rate'] > self.benchmark_win_rate
        )
        
        print(f"\nAll Benchmarks Met: {'✅ YES' if benchmarks_met else '❌ NO'}")
    
    def print_overall_summary(self):
        """Print overall summary across all periods"""
        if not self.results:
            print("No backtest results available.")
            return
        
        print("\n" + "="*80)
        print("OVERALL BACKTEST SUMMARY")
        print("="*80)
        
        # Calculate combined metrics
        total_initial_capital = self.results[next(iter(self.results))]['initial_capital']
        total_final_value = 0
        total_hodl_value = 0
        
        all_trades = []
        for period_label in self.results:
            total_final_value += self.results[period_label]['final_portfolio']
            total_hodl_value += self.results[period_label]['hodl_value']
            
            # Get trades for this period
            period_trades = []
            for trade in self.trades:
                if trade.get('period') == period_label:
                    period_trades.append(trade)
            
            all_trades.extend(period_trades)
        
        # Calculate overall return
        overall_return = (total_final_value / (total_initial_capital * len(self.results))) - 1
        overall_hodl_return = (total_hodl_value / (total_initial_capital * len(self.results))) - 1
        overall_outperformance = overall_return - overall_hodl_return
        
        # Calculate overall metrics
        win_trades = [t for t in all_trades if t.get('profit_loss', 0) > 0]
        overall_win_rate = len(win_trades) / len(all_trades) if all_trades else 0
        
        # Find worst drawdown across all periods
        worst_drawdown = 0
        for period_label in self.metrics:
            period_drawdown = self.metrics[period_label]['max_drawdown']
            if period_drawdown < worst_drawdown:
                worst_drawdown = period_drawdown
        
        # Print overall results
        print(f"Total Periods Tested: {len(self.results)}")
        print(f"Overall Strategy Return: {overall_return:.2%}")
        print(f"Overall HODL Return: {overall_hodl_return:.2%}")
        print(f"Overall Outperformance: {overall_outperformance:.2%}")
        print(f"Overall Win Rate: {overall_win_rate:.2%}")
        print(f"Worst Drawdown: {worst_drawdown:.2%}")
        print(f"Total Trades: {len(all_trades)}")
        
        # Check if overall performance meets benchmarks
        total_days = 0
        for period_name, (start_date, end_date) in self.test_periods.items():
            days = (datetime.strptime(end_date, "%Y-%m-%d") - datetime.strptime(start_date, "%Y-%m-%d")).days
            total_days += days
        
        years = total_days / 365
        annualized_strategy_return = (1 + overall_return) ** (1 / years) - 1
        annualized_hodl_return = (1 + overall_hodl_return) ** (1 / years) - 1
        annualized_outperformance = annualized_strategy_return - annualized_hodl_return
        
        print("\nOverall Benchmark Validation:")
        print(f"Annualized Strategy Return: {annualized_strategy_return:.2%}")
        print(f"Annualized HODL Return: {annualized_hodl_return:.2%}")
        print(f"Annualized Outperformance: {annualized_outperformance:.2%} (Target: ≥{self.benchmark_outperform_hodl:.0%})")
        print(f"Worst Drawdown: {worst_drawdown:.2%} (Target: <{self.benchmark_max_drawdown:.0%})")
        print(f"Overall Win Rate: {overall_win_rate:.2%} (Target: >{self.benchmark_win_rate:.0%})")
        
        benchmarks_met = (
            annualized_outperformance >= self.benchmark_outperform_hodl and
            abs(worst_drawdown) < self.benchmark_max_drawdown and
            overall_win_rate > self.benchmark_win_rate
        )
        
        print(f"\nAll Benchmarks Met: {'✅ YES' if benchmarks_met else '❌ NO'}")
    
    def plot_results(self, backtest_df, period_label=None):
        """Plot backtest results"""
        plt.figure(figsize=(14, 10))
        
        # Set style
        sns.set(style="darkgrid")
        
        # Plot 1: Portfolio Value
        plt.subplot(3, 1, 1)
        plt.plot(backtest_df['time'], backtest_df['portfolio_value'], label='Portfolio Value')
        
        # Mark buy and sell signals
        buys = backtest_df[backtest_df['signal'] == 'buy']
        sells = backtest_df[backtest_df['signal'] == 'sell']
        
        plt.scatter(buys['time'], buys['portfolio_value'], color='green', marker='^', s=100, label='Buy')
        plt.scatter(sells['time'], sells['portfolio_value'], color='red', marker='v', s=100, label='Sell')
        
        plt.title(f'Portfolio Value Over Time {period_label or ""}')
        plt.ylabel('Portfolio Value ($)')
        plt.legend()
        plt.grid(True)
        
        # Plot 2: BTC Price with EMA
        plt.subplot(3, 1, 2)
        plt.plot(backtest_df['time'], backtest_df['close'], label='BTC Price')
        plt.plot(backtest_df['time'], backtest_df['ema50'], label='EMA 50', alpha=0.7)
        plt.plot(backtest_df['time'], backtest_df['ema200'], label='EMA 200', alpha=0.7)
        
        # Mark buy and sell signals
        plt.scatter(buys['time'], buys['close'], color='green', marker='^', s=100, label='Buy')
        plt.scatter(sells['time'], sells['close'], color='red', marker='v', s=100, label='Sell')
        
        plt.title('BTC Price with EMAs')
        plt.ylabel('Price ($)')
        plt.legend()
        plt.grid(True)
        
        # Plot 3: RSI
        plt.subplot(3, 1, 3)
        plt.plot(backtest_df['time'], backtest_df['rsi'], label='RSI')
        plt.axhline(y=70, color='r', linestyle='-', alpha=0.3)
        plt.axhline(y=30, color='g', linestyle='-', alpha=0.3)
        plt.axhline(y=50, color='b', linestyle='--', alpha=0.2)
        
        plt.title('RSI Indicator')
        plt.ylabel('RSI')
        plt.ylim(0, 100)
        plt.legend()
        plt.grid(True)
        
        plt.tight_layout()
        plt.savefig(f'backtest_results_{period_label or "overall"}.png')
        plt.show()
    
    def save_results(self, filename='backtest_results.json'):
        """Save backtest results to a file"""
        # Convert datetime objects to strings for JSON serialization
        serializable_results = {}
        
        for period, result in self.results.items():
            serializable_results[period] = {k: v for k, v in result.items()}
        
        serializable_metrics = self.metrics.copy()
        
        serializable_trades = []
        for trade in self.trades:
            serializable_trade = trade.copy()
            if isinstance(serializable_trade.get('entry_time'), pd.Timestamp):
                serializable_trade['entry_time'] = serializable_trade['entry_time'].isoformat()
            if isinstance(serializable_trade.get('exit_time'), pd.Timestamp):
                serializable_trade['exit_time'] = serializable_trade['exit_time'].isoformat()
            serializable_trades.append(serializable_trade)
        
        data = {
            'results': serializable_results,
            'metrics': serializable_metrics,
            'trades': serializable_trades
        }
        
        with open(filename, 'w') as f:
            json.dump(data, f, indent=4)
        
        print(f"Results saved to {filename}")

# Import your strategy
from strategy import CoinbaseBTCStrategy

# Run the backtest
if __name__ == "__main__":
    # Create backtester
    backtester = BTCStrategyBacktester(CoinbaseBTCStrategy)
    
    # Run all periods
    all_results = backtester.run_all_periods()
    
    # Save results
    backtester.save_results()
    
    # Plot results for a specific period (e.g., parabolic_rally)
    parabolic_rally_data = all_results.get('parabolic_rally')
    if parabolic_rally_data:
        backtester.plot_results(parabolic_rally_data['backtest_df'], 'parabolic_rally')
    
    # Plot results for all periods combined
    # This would require combining all the backtest dataframes, which is more complex
    # and not implemented in this example