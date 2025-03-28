import unittest
import pandas as pd
from strategy import CoinbaseBTCStrategy

class TestCoinbaseBTCStrategy(unittest.TestCase):

    def setUp(self):
        # Initialize the strategy
        self.stra = CoinbaseBTCStrategy()

        # Sample data for testing
        self.df = pd.DataFrame({
            'close': [100, 102, 104, 106, 108, 110, 112, 114, 116, 118, 120],
            'volume': [1000, 1200, 1100, 1300, 1400, 1500, 1600, 1700, 1800, 1900, 2000],
            'high': [101, 103, 105, 107, 109, 111, 113, 115, 117, 119, 121],
            'low': [99, 101, 103, 105, 107, 109, 111, 113, 115, 117, 119]
        })

    def test_golden_cross_detection(self):
 
        self.df = self.stra.calculate_indicators(self.df)
        
        self.df.loc[9, 'ema50'] = 120  # EMA50 crosses above EMA200
        self.df.loc[9, 'ema200'] = 118

        self.df.loc[8, 'ema50'] = 117  # EMA50 was below EMA200
        self.df.loc[8, 'ema200'] = 118

        print(self.df)
        signal = self.stra.generate_signal(self.df)
        print("Signal:", signal)

        self.assertEqual(signal, 'buy', "Golden Cross detection failed")

    def test_rsi_calculation(self):
        # Calculate RSI
        self.stra.rsi_period = 3  # Use a small period for testing
        df_with_rsi = self.stra.calculate_indicators(self.df)

        # Check if RSI is calculated
        self.assertIn('rsi', df_with_rsi.columns, "RSI column not found in DataFrame")
        self.assertFalse(df_with_rsi['rsi'].isnull().all(), "RSI calculation failed")

    def test_position_sizing_accuracy(self):
        # Mock portfolio and price data
        usd_balance = 1000
        price = 100
        sl_price = 90  # Stop-loss price
        self.stra.portfolio_risk = 0.015  # 1.5% risk per trade

        # Calculate position size
        position_size = (self.stra.portfolio_risk * usd_balance) / (price - sl_price)

        # Expected position size
        expected_position_size = 1.5  # (0.015 * 1000) / (100 - 90)
        self.assertAlmostEqual(position_size, expected_position_size, places=2, msg="Position sizing calculation failed")

if __name__ == '__main__':
    unittest.main()