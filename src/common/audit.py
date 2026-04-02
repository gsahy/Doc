"""
审计日志 — Python 服务公共模块
对应白皮书 Section 1.1: Auditability and Evidence-Based Compliance

链式哈希结构确保防篡改：
  hash(record_N) = SHA256(content_N + hash(record_{N-1}))
"""

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Optional

# 全局状态（生产环境应持久化到 DB）
_last_hash = "genesis"
_audit_records: list = []


class AuditLogger:
    async def record(self, action: str, data: dict = {}) -> dict:
        global _last_hash

        record_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        previous_hash = _last_hash

        content = json.dumps({
            "id": record_id,
            "action": action,
            "timestamp": timestamp,
            "data": data,
            "previousHash": previous_hash,
        }, sort_keys=True)

        current_hash = hashlib.sha256(content.encode()).hexdigest()
        _last_hash = current_hash

        record = {
            "id": record_id,
            "action": action,
            "timestamp": timestamp,
            "data": data,
            "previousHash": previous_hash,
            "hash": current_hash,
        }

        _audit_records.append(record)

        # TODO: 持久化到数据库
        print(f"[AUDIT] {action} | {json.dumps({k: v for k, v in data.items() if k != 'keyMaterial'})}")

        return record


_audit_logger_instance = AuditLogger()


def get_audit_logger() -> AuditLogger:
    return _audit_logger_instance
