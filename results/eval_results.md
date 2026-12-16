# Evaluation Results — LangGraph Multi-Tool Agent

- Mode: real LLM
- Tasks: 10

| Metric | Value |
| --- | --- |
| Task success (tools + approval + answer) | 10/10 = 100% |
| Approval gate correct | 10/10 |
| Answer contains expected facts | 10/10 |

| # | Task | Tool trace | Approval | Tools | Answer | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 退款政策是什么？ | search_docs | Y | Y | Y | PASS |
| 2 | SLA 里 P1 故障多久恢复？ | search_docs | Y | Y | Y | PASS |
| 3 | 基础版 API 限流是多少？ | search_docs→search_docs | Y | Y | Y | PASS |
| 4 | 统计一下订单数量 | sql_query | Y | Y | Y | PASS |
| 5 | 所有订单的销售总额是多少？ | sql_query→sql_query | Y | Y | Y | PASS |
| 6 | 列出所有客户 | sql_query | Y | Y | Y | PASS |
| 7 | 哪些订单逾期了？ | search_docs→sql_query→search_docs→search_docs→sql_query | Y | Y | Y | PASS |
| 8 | 给张伟发一封邮件催他处理待付款订单 | sql_query→search_docs→sql_query→sql_query→send_email | Y | Y | Y | PASS |
| 9 | 把逾期订单名单发邮件给 boss@example.com | sql_query→search_docs→sql_query→search_docs→send_email | Y | Y | Y | PASS |
| 10 | 把客户名单发邮件给 sales@example.com | sql_query→search_docs→search_docs→search_docs→send_email | Y | Y | Y | PASS |
