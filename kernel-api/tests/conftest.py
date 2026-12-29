# -*- coding: utf-8 -*-
"""pytest 环境隔离：
- STATION_KERNEL_API_ROOT 指向临时目录（data 不污染真实 data/，排行榜测试完全隔离）
- STATION_C_ROOT 指向 C 根目录（只读）
- STATION_ALLOW_TEMPLATE=1 + set_force_local(True)：测试零网络零等待。
  生产环境不设该变量，模板降级路径不可达（平台不内置模型）。
- STATION_TEACHER_PASSWORD 固定，教师预置账号可预期登录。
"""
import os
import sys
import tempfile
import pathlib

C_ROOT = str(pathlib.Path(__file__).resolve().parents[2] / "engine")
TMP_ROOT = pathlib.Path(tempfile.mkdtemp(prefix="kernel-api-test-"))
os.environ["STATION_KERNEL_API_ROOT"] = str(TMP_ROOT)
os.environ["STATION_C_ROOT"] = C_ROOT
os.environ["STATION_ALLOW_TEMPLATE"] = "1"
os.environ["STATION_TEACHER_PASSWORD"] = "teacher-2026"

# conftest 自己先进入 kernel-api 目录导入 main（模拟 uvicorn 启动目录）
KERNEL_DIR = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, C_ROOT)
# KERNEL_DIR 必须在 C_ROOT 之前（C 根目录也有一个 main.py，不能让它抢到导入优先级）
sys.path.insert(0, str(KERNEL_DIR))

import main  # noqa: E402
from station_graph import llm_client  # noqa: E402

llm_client.set_force_local(True)

# 供测试用例访问
app = main.app
MAIN = main
TMP = TMP_ROOT
