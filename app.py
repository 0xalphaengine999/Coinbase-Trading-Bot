from flask import Flask, request, jsonify
from strategy import CoinbaseBTCStrategy
from backtest import BTCStrategyBacktester

app = Flask(__name__)

# Initialize the strategy
strategy = CoinbaseBTCStrategy()

@app.route('/')
def home():
    return jsonify({"message": "Coinbase Trading Bot API is running!"})


@app.route('/signal', methods=['POST'])
def catch_signal():
    """Execute a trade based on the signal."""
    try:
        data = request.json
        # signal = data.get("signal")
        print(data)
        return jsonify({"message": "Signal received!"}), 200
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == '__main__':
    app.run(debug=True, port=80)