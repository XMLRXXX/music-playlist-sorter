"""网易云音乐 weapi / eapi 加密，供纯 Python 接口适配器使用。"""
from __future__ import annotations

import base64
import hashlib
import json
import random
import string

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.serialization import load_pem_public_key

IV = b"0102030405060708"
PRESET_KEY = b"0CoJUm6Qyw8W8jud"
EAPI_KEY = b"e82ckenh8dichen8"
BASE62 = string.ascii_lowercase + string.ascii_uppercase + string.digits
PUBLIC_KEY_PEM = b"""-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDgtQn2JZ34ZC28NWYpAUd98iZ37BUrX/aKzmFbt7clFSs6sXqHauqKWqdtLkF2KexO40H1YTX8z2lSgBBOAxLsvaklV8k4cBFK9snQXE9/DDaFt6Rr7iVZMldczhC0JNgTz+SHXT6CBHuX3e9SdB1Ua44oncaTWz7OBGLbCiK45wIDAQAB
-----END PUBLIC KEY-----"""
_PUB_NUMBERS = None


def _aes_cbc_b64(text: bytes, key: bytes) -> str:
    padder = padding.PKCS7(128).padder()
    data = padder.update(text) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(IV)).encryptor()
    return base64.b64encode(encryptor.update(data) + encryptor.finalize()).decode("ascii")


def _aes_ecb_hex(text: bytes, key: bytes) -> str:
    padder = padding.PKCS7(128).padder()
    data = padder.update(text) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return (encryptor.update(data) + encryptor.finalize()).hex().upper()


def weapi_encrypt(obj: dict) -> dict[str, str]:
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    secret = "".join(random.choice(BASE62) for _ in range(16))
    first = _aes_cbc_b64(text, PRESET_KEY).encode("ascii")
    params = _aes_cbc_b64(first, secret.encode("ascii"))
    global _PUB_NUMBERS
    if _PUB_NUMBERS is None:
        pub = load_pem_public_key(PUBLIC_KEY_PEM)
        if not isinstance(pub, rsa.RSAPublicKey):
            raise ValueError("invalid public key")
        numbers = pub.public_numbers()
        _PUB_NUMBERS = (numbers.n, numbers.e)
    n, e = _PUB_NUMBERS
    raw = secret[::-1].encode("ascii")
    enc = pow(int.from_bytes(raw, "big"), e, n).to_bytes(128, "big").hex()
    return {"params": params, "encSecKey": enc}


def eapi_encrypt(uri: str, obj: dict) -> dict[str, str]:
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.md5(f"nobody{uri}use{text}md5forencrypt".encode("utf-8")).hexdigest()
    raw = f"{uri}-36cd479b6b5-{text}-36cd479b6b5-{digest}".encode("utf-8")
    return {"params": _aes_ecb_hex(raw, EAPI_KEY)}