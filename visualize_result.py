import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
import json

def load_backtest_results(filename='backtest_results.json'):
    """Load backtest results from a file"""
    with open(filename, 'r') as f:
        data = json.load(f)
    return data

def visualize_performance_comparison(results):
    """Visualize performance comparison across different periods"""
    periods = list(results['results'].keys())
    strategy_returns = [results['results'][p]['strategy_return'] * 100 for p in periods]
    hodl_returns = [results['results'][p]['hodl_return'] * 100 for p in periods]
    outperformance = [results['results'][p]['outperformance'] * 100 for p in periods]
    
    # Create a DataFrame for easier plotting
    df = pd.DataFrame({
        'Period': periods,
        'Strategy Return (%)': strategy_returns,
        'HODL Return (%)': hodl_returns,
        'Outperformance (%)': outperformance
    })
    
    # Plot
    plt.figure(figsize=(12, 8))
    
    # Bar chart
    ax = plt.subplot(111)
    width = 0.25
    x = np.arange(len(periods))
    
    ax.bar(x - width, strategy_returns, width, label='Strategy Return (%)', color='blue', alpha=0.7)
    ax.bar(x, hodl_returns, width, label='HODL Return (%)', color='orange', alpha=0.7)
    ax.bar(x + width, outperformance, width, label='Outperformance (%)', color='green', alpha=0.7)
    
    ax.set_xticks(x)
    ax.set_xticklabels(periods, rotation=45)
    ax.set_ylabel('Return (%)')
    ax.set_title('Performance Comparison Across Periods')
    ax.legend()
    ax.grid(True, alpha=0.3)
    
    # Add value labels on top of bars
    for i, v in enumerate(strategy_returns):
        ax.text(i - width, v + (5 if v > 0 else -15), f'{v:.1f}%', ha='center', fontweight='bold')
    
    for i, v in enumerate(hodl_returns):
        ax.text(i, v + (5 if v > 0 else -15), f'{v:.1f}%', ha='center', fontweight='bold')
    
    for i, v in enumerate(outperformance):
        ax.text(i + width, v + (5 if v > 0 else -15), f'{v:.1f}%', ha='center', fontweight='bold')
    
    plt.tight_layout()
    plt.savefig('performance_comparison.png')
    plt.show()

def visualize_metrics_comparison(results):
    """Visualize metrics comparison across different periods"""
    periods = list(results['metrics'].keys())
    metrics_to_plot = ['sharpe_ratio', 'sortino_ratio', 'max_drawdown', 'win_rate', 'profit_factor']
    
    # Create a DataFrame for easier plotting
    data = []
    for period in periods:
        row = {'Period': period}
        for metric in metrics_to_plot:
            value = results['metrics'][period][metric]
            # Convert to percentage for certain metrics
            if metric in ['max_drawdown', 'win_rate']:
                value = value * 100
            row[metric] = value
        data.append(row)
    
    df = pd.DataFrame(data)
    
    # Plot
    plt.figure(figsize=(15, 10))
    
    # Create subplots for each metric
    for i, metric in enumerate(metrics_to_plot, 1):
        ax = plt.subplot(2, 3, i)
        
        # Bar chart
        bars = ax.bar(df['Period'], df[metric], color=sns.color_palette("viridis", len(periods)))
        
        # Add value labels
        for bar in bars:
            height = bar.get_height()
            ax.text(bar.get_x() + bar.get_width()/2., height + 0.05,
                    f'{height:.2f}{"%" if metric in ["max_drawdown", "win_rate"] else ""}',
                    ha='center', va='bottom', fontsize=9)
        
        # Set title and labels
        metric_name = ' '.join(word.capitalize() for word in metric.split('_'))
        if metric in ['max_drawdown', 'win_rate']:
            metric_name += ' (%)'
        ax.set_title(metric_name)
        ax.set_xticklabels(df['Period'], rotation=45)
        ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig('metrics_comparison.png')
    plt.show()

def visualize_trade_analysis(results):
    """Visualize trade analysis"""
    trades = results['trades']
    
    # Convert to DataFrame
    df = pd.DataFrame(trades)
    
    # Convert string dates to datetime
    df['entry_time'] = pd.to_datetime(df['entry_time'])
    df['exit_time'] = pd.to_datetime(df['exit_time'])
    
    # Calculate holding period in days
    df['holding_period'] = (df['exit_time'] - df['entry_time']).dt.total_seconds() / (24 * 60 * 60)
    
    # Categorize trades
    df['trade_result'] = np.where(df['profit_loss'] > 0, 'Win', 'Loss')
    
    # Plot 1: Trade P&L Distribution
    plt.figure(figsize=(15, 10))
    
    plt.subplot(2, 2, 1)
    sns.histplot(df['profit_loss_pct'] * 100, bins=20, kde=True)
    plt.axvline(x=0, color='r', linestyle='--')
    plt.title('Trade P&L Distribution (%)')
    plt.xlabel('Profit/Loss (%)')
    plt.ylabel('Frequency')
    
    # Plot 2: Cumulative P&L
    plt.subplot(2, 2, 2)
    df['cumulative_pnl'] = df['profit_loss'].cumsum()
    plt.plot(range(len(df)), df['cumulative_pnl'])
    plt.title('Cumulative P&L')
    plt.xlabel('Trade Number')
    plt.ylabel('Cumulative P&L ($)')
    plt.grid(True)
    
    # Plot 3: Win/Loss by Exit Reason
    plt.subplot(2, 2, 3)
    exit_reason_counts = df.groupby(['exit_reason', 'trade_result']).size().unstack(fill_value=0)
    exit_reason_counts.plot(kind='bar', stacked=True)
    plt.title('Win/Loss by Exit Reason')
    plt.xlabel('Exit Reason')
    plt.ylabel('Count')
    plt.legend(title='Result')
    
    # Plot 4: Holding Period vs P&L
    plt.subplot(2, 2, 4)
    plt.scatter(df['holding_period'], df['profit_loss_pct'] * 100, 
                c=df['profit_loss_pct'] > 0, cmap='coolwarm', alpha=0.7)
    plt.axhline(y=0, color='r', linestyle='--')
    plt.title('Holding Period vs P&L')
    plt.xlabel('Holding Period (days)')
    plt.ylabel('Profit/Loss (%)')
    plt.colorbar(label='Win/Loss')
    plt.grid(True)
    
    plt.tight_layout()
    plt.savefig('trade_analysis.png')
    plt.show()

def visualize_drawdowns(results):
    """Visualize drawdowns across periods"""
    periods = list(results['metrics'].keys())
    drawdowns = [results['metrics'][p]['max_drawdown'] * 100 for p in periods]
    
    plt.figure(figsize=(10, 6))
    bars = plt.bar(periods, drawdowns, color='red', alpha=0.7)
    
    # Add value labels
    for bar in bars:
        height = bar.get_height()
        plt.text(bar.get_x() + bar.get_width()/2., height - 1,
                f'{height:.1f}%', ha='center', va='bottom', color='white', fontweight='bold')
    
    plt.axhline(y=-35, color='orange', linestyle='--', label='Benchmark (35%)')
    plt.title('Maximum Drawdown by Period')
    plt.ylabel('Drawdown (%)')
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig('drawdowns.png')
    plt.show()

if __name__ == "__main__":
    # Load results
    results = load_backtest_results()
    
    # Visualize performance comparison
    visualize_performance_comparison(results)
    
    # Visualize metrics comparison
    visualize_metrics_comparison(results)
    
    # Visualize trade analysis
    visualize_trade_analysis(results)
    
    # Visualize drawdowns
    visualize_drawdowns(results)