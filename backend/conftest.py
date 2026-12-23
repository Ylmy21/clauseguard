# 置于 backend/ 根目录，使 pytest 能 import app 包
import os

# 单元测试不写内测留存（EVAL_CAPTURE）：环境变量优先于 .env 文件，
# 防止 .env 开启留存后 pytest 的审查混进管理面板数据
os.environ.setdefault("EVAL_CAPTURE", "0")
