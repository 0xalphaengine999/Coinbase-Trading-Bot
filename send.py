import requests
from token_generate import build_jwt
import uuid
import json

# First get the accounts to find the SOL account ID
JWT_TOKEN_ACCOUNTS = build_jwt("GET api.coinbase.com/api/v3/brokerage/accounts")

def get_sol_account_id():
    headers = {
        "Authorization": f"Bearer {JWT_TOKEN_ACCOUNTS}"
    }
    response = requests.get("https://api.coinbase.com/api/v3/brokerage/accounts", headers=headers)
    accounts = response.json()
    


    # Find the SOL account
    sol_account = next((acc for acc in accounts['accounts'] if acc['currency'] == 'SOL'), None)
    if not sol_account:
        raise Exception("No SOL account found")
    return sol_account['uuid']

def send_money():
    # Get SOL account ID
    account_id = get_sol_account_id()
    
    # Generate new JWT with the specific account endpoint
    jwt_token = build_jwt(f"POST api.coinbase.com/v2/accounts/{account_id}/transactions")
    
    # Generate headers with JWT for authentication
    headers = {
        "Authorization": f"Bearer {jwt_token}"
    }

    idem = str(uuid.uuid4())
    print(f"Using idempotency key: {idem}")
    
    data = {
        "type": "send",
        "to": "H74sUnPLaWMB5xja3NBezVsWx53THMmASfZSRU5oXbQj",
        "amount": "0.2",
        "currency": "SOL",
        "idem": idem,
        "network": "solana",
        "travel_rule_data": {
            "beneficiary_wallet_type": "WALLET_TYPE_SELF_HOSTED",  # Since it's a Solana address
            "is_self": "IS_SELF_FALSE",  # Not sending to self
            "beneficiary_name": "Recipient Name",  # Legal name of the recipient
            "beneficiary_address": {
                "address1": "",  # Street address
                "address2": "",  # Additional address info
                "address3": "",  # Additional address info
                "city": "London",      # City
                "state": "",     # State/Province
                "postal_code": "", # ZIP/Postal code
                "country": "GB"    # Country code
            },
            # "beneficiary_financial_institution": "",  # Not needed for unhosted wallet
            # "transfer_purpose": "Send SOL"  # Purpose of transfer
        }
    }

    # Make the API request
    endpoint_url = f"https://api.coinbase.com/v2/accounts/{account_id}/transactions"
    print(f"Sending request to: {endpoint_url}")
    response = requests.post(endpoint_url, json=data, headers=headers)
    
    result = response.json()
    print(f"Response: {json.dumps(result, indent=2)}")
    return result

if __name__ == "__main__":
    send_money()
    # result = get_sol_account_id()
    # print(result)