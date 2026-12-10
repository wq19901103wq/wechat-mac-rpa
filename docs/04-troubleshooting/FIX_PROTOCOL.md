# OCR 噪声混入提示词复盘

2026-05-16。现行定位方法见[故障排查索引](INDEX.md)，修复流程见 [AGENTS.md](../../AGENTS.md)。

**症状**：Bot 回复混乱，prompt 中出现 "05/06"、"1000"、"i0i0" 等无关内容。

**错误修复**：
1. 误把 `_run_local_only` 返回 `messages=[]` 当成 bug，添加了 `_extract_local_messages` 强制输出消息
2. 本地 OCR 的 `message_candidates` 包含聊天列表日期、数字碎片、图标文字，全部进了 session 历史

**正确修复**：
- 只扩大 `message_region`（y2 从 0.85 → 0.97），让底部新消息能被像素差异检测到
- 本地路径保持返回 `messages=[]`，由 API 路径负责提取准确消息
