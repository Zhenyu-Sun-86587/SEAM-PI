# Ascend C 8.3.RC1 local knowledge base

## 在服务器上使用

从仓库根目录执行。只需要 Linux 和带 SQLite FTS5 的 Python 3.10+。

```bash
python3 src/scripts/query_kb.py symbol DataCopyPad --limit 1
python3 src/scripts/query_kb.py example MatmulCustomMultiCore --limit 1
python3 src/scripts/query_kb.py error 507015 --limit 1
```

首次查询、Controlled 首次查库或 Autonomous 默认启动时，若缺少 `index/kb.sqlite`，会将随仓库下载的 `snapshot.zip` 解压到本目录，需约 260 MiB 可写空间。无需联网。已有索引、同名资料和自定义数据库会保留。只读部署可先执行上面的查询，再将目录设为只读。

[快照清单](index/snapshot.json)对应 CANN 8.3.0.1.200。7 张卡片和 271 份文档共生成 2,295 个文档片段。另有 243,153 条符号记录和 1,119 份样例文件。压缩包内含 SQLite 索引、清单以及被索引的上游文档和样例。题目、评测结果、会话、CANN 安装包和原始 SDK 头文件需与知识库分开管理。

符号查询的 `header_path` 在快照中相对 CANN 根目录，`abs_path` 根据 `ASCEND_TOOLKIT_HOME`、`ASCEND_HOME_PATH`、`ASCEND_CANN_PACKAGE_PATH` 或默认目录解析。请对照目标服务器的实际头文件。需按本机 CANN 重建时，先加载 CANN 环境并执行一次上述查询以展开文档，再运行 `python3 src/scripts/build_ascendc_kb.py`。该命令会更新本机的默认索引和清单。

## 资料来源

以下第三方资料用于昇腾算子开发，保留各自的版权声明与许可。SEAM 对文档分段，对样例生成预览，对头文件提取符号和声明，并把路径转换为相对路径。

| 资料 | 随附许可 |
| --- | --- |
| [Ascend Agent Skills](https://github.com/Ascend/agent-skills) | [MulanPSL 2.0](licenses/MulanPSL-2.0) |
| [Ascend C 高阶 API](https://gitee.com/ascend/ascendc-api-adv) 和 [CATLASS](https://gitee.com/ascend/CATLASS) 文档 | [CANN 1.0](licenses/CANN-1.0) |
| [Ascend Samples](https://github.com/Ascend/samples) 和 [CANN Samples](https://gitcode.com/cann/cann-samples) 样例资料 | [Apache 2.0](licenses/Apache-2.0) 和 [CANN 2.0](licenses/CANN-2.0)，按上游版本适用 |

## Retrieval order

Use the smallest, most curated source first:

1. `cards/*.md` — T0/T1 distilled cards. Read these first.
2. `index/manifest.json` — check `cann_version`, coverage, and source status.
3. `query_kb.py symbol/error/search` — query the curated index.
4. Official raw docs under `raw_docs/` — only when the cards/index are insufficient.

Do not start by grepping raw docs or the entire CANN installation. Raw docs are
a fallback, not the first retrieval target.

## Index

- DB: `index/kb.sqlite`
- Manifest: `index/manifest.json`
- Header coverage includes `include/` and `tikcpp/tikcfw` (CANN kernel API),
  with symlinks followed.
- Operator examples depend on successful sync of the `ops-*` sources; if the
  example count is 0, `query_kb.py example` will return no matches.
