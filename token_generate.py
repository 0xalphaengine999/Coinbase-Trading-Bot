import jwt
from cryptography.hazmat.primitives import serialization
import time
import secrets
import dotenv
import os

dotenv.load_dotenv()

key_name = os.getenv('COINBASE_API_KEY')
key_secret = os.getenv('COINBASE_API_SECRET')

def build_jwt(uri):
    private_key_bytes = key_secret.encode('utf-8')
    private_key = serialization.load_pem_private_key(private_key_bytes, password=None)
    jwt_payload = {
        'sub': key_name,
        'iss': "cdp",
        'nbf': int(time.time()),
        'exp': int(time.time()) + 3600,  # Increased expire time to 1 hour
        'uri': uri,
    }
    jwt_token = jwt.encode(
        jwt_payload,
        private_key,
        algorithm='ES256',
        headers={'kid': key_name, 'nonce': secrets.token_hex()},
    )
    return jwt_token