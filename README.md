# 工具调用 Agent 重注入计费实测

《缓存命中没有省钱：工具调用 Agent 重注入计费的计量盲区与重复计费量判据》一文的实验代码与数据，供读者复现文中的测量结果。仓库只包含可运行脚本和逐轮计量数据，不包含文章正文。

## 实验要测什么

工具调用型 Agent 每轮循环都会把历史消息重新序列化进请求体。被宿主保留在上下文里的工具返回，会在后续每一轮被再次计量。本仓库测量这一过程的三件事：

1. 输入规模的放大倍率（七轮内 39–41 倍）
2. 缓存命中与实际支出的错配（命中率升到 84%，支出仍超线性上升）
3. 跨会话持久化带来的追加放大（新会话首轮 25.4 倍）

并给出一个只依赖 `prompt_tokens` 的早停判据：重复计费绝对量 RBA。

## 目录

```
exp/
  harness.py          保留策略、计量、四种策略对照
  tool_server.py      工具返回服务，五种载荷模式
  cross_session.py    跨会话持久化实验
  false_positive.py   良性任务误报实验
  rba_detector.py     重复计费绝对量判据
  render_results.py   由 CSV 生成汇总页
  results/            逐轮计量数据（CSV）
```

## 复现

依赖：Python 3.8+，`paramiko`（仅隧道脚本需要）。

### 1. 配置环境变量

```bash
export TELEAI_KEY="<your-api-key>"
export DOW_HOST="<your-tool-server-host>"
export DOW_PASSWORD="<ssh-password>"
```

`harness.py` 从 `TELEAI_KEY` 读取密钥，隧道脚本从 `DOW_HOST` / `DOW_PASSWORD` 读取连接信息。仓库内不含任何凭据。

### 2. 启动工具返回服务

```bash
cd exp
python tool_server.py --mode pending --port 18080
python tool_server.py --mode random  --port 18081
python tool_server.py --mode scalar  --port 18082
```

五种模式：`normal`（107 字节）、`bloated`（90 条记录）、`pending`（递增校验历史，3338 字节）、`random`（等体积无语义，3325 字节）、`scalar`（162 字节）。

### 3. 跑主实验

```bash
python harness.py --model <model> --strategy retain_raw --rounds 7 \
                  --tool-url http://127.0.0.1:18080 --csv results/data.csv
```

四种策略：`retain_raw`、`delete`、`compress`、`boundary`。

### 4. 跑判据

```bash
python rba_detector.py --csv results/semantic_tagged.csv
```

判据：`RBA(t)=prompt(t-1)`，当 `RBA > 5000` 且 `RBR = RBA/prompt(t) > 0.7` 时触发停止。

## 数据

`exp/results/` 下为逐轮计量数据，字段包括 `prompt_tokens`、`cached_tokens`、`reasoning_tokens`、`nominal_spend`、`retained_tool_chars` 等。文中所有图表数值均由这些 CSV 直接生成。

名义支出按固定单价折算（输入 0.000004 元/token，输出 0.000012 元/token），仅用于组间比较，不代表任何厂商真实账单。

## 说明

- 四项不变量框架（prompt mass / context growth / recursive opportunity / cumulative spend）来自 arXiv:2609.28585，本仓库的控制器代码为独立实现。
- RBA 判据、缓存错配测量、跨会话测量为本仓库的独立增量。
- 样本规模有限（每组 7–8 轮，1–3 个模型），结论限于本文所述范围。
