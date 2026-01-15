# -*- coding: utf-8 -*-
"""安全存储模块

提供 API Key 等敏感信息的加密存储功能。
使用 cryptography 库的 Fernet 对称加密。
"""

from pathlib import Path
from typing import Optional
from cryptography.fernet import Fernet, InvalidToken
import base64
import hashlib


class SecureStorage:
    """安全存储类

    提供敏感信息（如 API Key）的加密存储功能。

    使用 Fernet 对称加密算法，密钥存储在本地文件中。
    """

    _DEFAULT_KEY_DIR = "config"
    _KEY_FILE_NAME = ".encryption_key"

    def __init__(self, key_dir: Optional[Path] = None):
        """初始化安全存储

        Args:
            key_dir: 密钥文件存储目录，默认为 config/
        """
        if key_dir is None:
            key_dir = Path(self._DEFAULT_KEY_DIR)
        self._key_dir = Path(key_dir)
        self._key_path = self._key_dir / self._KEY_FILE_NAME
        self._cipher = Fernet(self._get_or_create_key())

    def _get_or_create_key(self) -> bytes:
        """获取或创建加密密钥

        Returns:
            加密密钥（32 字节）
        """
        # 确保目录存在
        self._key_dir.mkdir(parents=True, exist_ok=True)

        # 如果密钥文件存在，读取它
        if self._key_path.exists():
            key_data = self._key_path.read_bytes()
            # 验证密钥长度（Fernet 需要 32 字节 base64 编码后 44 字节）
            if len(key_data) == 44:
                try:
                    return key_data
                except Exception:
                    pass

        # 创建新密钥
        key = Fernet.generate_key()
        self._key_path.write_bytes(key)
        # 设置文件权限（仅当前用户可读写）
        try:
            import os
            import stat
            os.chmod(self._key_path, stat.S_IRUSR | stat.S_IWUSR)
        except Exception:
            pass  # Windows 可能不支持

        return key

    def encrypt(self, data: str) -> str:
        """加密字符串数据

        Args:
            data: 明文字符串

        Returns:
            加密后的 Base64 编码字符串

        Raises:
            ValueError: 数据为空时
        """
        if not data:
            return ""

        # 转换为字节并加密
        data_bytes = data.encode('utf-8')
        encrypted_bytes = self._cipher.encrypt(data_bytes)

        # Base64 编码返回
        return base64.b64encode(encrypted_bytes).decode('ascii')

    def decrypt(self, encrypted_data: str) -> str:
        """解密字符串数据

        Args:
            encrypted_data: 加密的 Base64 编码字符串

        Returns:
            解密后的明文字符串

        Raises:
            InvalidToken: 解密失败（数据被篡改或密钥不匹配）
            ValueError: 数据为空时
        """
        if not encrypted_data:
            return ""

        # Base64 解码
        encrypted_bytes = base64.b64decode(encrypted_data.encode('ascii'))

        # 解密
        decrypted_bytes = self._cipher.decrypt(encrypted_bytes)

        return decrypted_bytes.decode('utf-8')

    def encrypt_api_key(self, api_key: str) -> str:
        """加密 API Key

        这是 encrypt() 的便捷方法，专门用于 API Key。

        Args:
            api_key: API Key 明文

        Returns:
            加密后的 API Key
        """
        return self.encrypt(api_key)

    def decrypt_api_key(self, encrypted_api_key: str) -> str:
        """解密 API Key

        这是 decrypt() 的便捷方法，专门用于 API Key。

        Args:
            encrypted_api_key: 加密的 API Key

        Returns:
            API Key 明文
        """
        return self.decrypt(encrypted_api_key)

    def mask_api_key(self, api_key: str, visible_chars: int = 4) -> str:
        """脱敏显示 API Key

        Args:
            api_key: API Key（明文或密文均可）
            visible_chars: 首尾保留的可见字符数

        Returns:
            脱敏后的 API Key

        Examples:
            >>> mask_api_key("sk-1234567890abcdef")
            'sk-12****cdef'
        """
        if not api_key:
            return "****"

        length = len(api_key)
        if length <= visible_chars * 2:
            return "****"

        return f"{api_key[:visible_chars]}{'*' * 4}{api_key[-visible_chars:]}"

    def rotate_key(self) -> None:
        """轮换加密密钥

        生成新的加密密钥，旧密钥将被替换。
        注意：使用旧密钥加密的数据将无法解密。

        Raises:
            RuntimeError: 密钥轮换失败
        """
        try:
            # 生成新密钥
            new_key = Fernet.generate_key()
            new_cipher = Fernet(new_key)

            # 更新密钥文件
            self._key_path.write_bytes(new_key)
            self._cipher = new_cipher

        except Exception as e:
            raise RuntimeError(f"密钥轮换失败: {e}")

    def delete_key(self) -> bool:
        """删除加密密钥

        Returns:
            是否删除成功
        """
        if self._key_path.exists():
            self._key_path.unlink()
            return True
        return False


# 全局单例实例（可选）
_global_secure_storage: Optional[SecureStorage] = None


def get_secure_storage() -> SecureStorage:
    """获取全局安全存储实例（单例模式）

    Returns:
        SecureStorage 实例
    """
    global _global_secure_storage
    if _global_secure_storage is None:
        _global_secure_storage = SecureStorage()
    return _global_secure_storage
