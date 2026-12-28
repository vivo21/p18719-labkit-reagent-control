from __future__ import annotations

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from .db import get_db
from .errors import api_error
from .models import User


def get_actor(
    x_user_id: int | None = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> User:
    if x_user_id is None:
        raise api_error(401, "unauthenticated", "缺少 X-User-Id 请求头")
    actor = db.get(User, x_user_id)
    if actor is None:
        raise api_error(401, "unauthenticated", "当前用户不存在")
    return actor
