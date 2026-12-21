# Evaluation Results — LangGraph Multi-Tool Agent

- Mode: offline scripted planner
- Tasks: 30

| Metric | Value |
| --- | --- |
| Task success (tools + approval + answer) | 30/30 = 100% |
| Approval gate correct | 30/30 |
| Answer contains expected facts | 30/30 |

| # | Task | Tool trace | Approval | Tools | Answer | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 退款政策是什么？ | search_docs | Y | Y | Y | PASS |
| 2 | SLA 里 P1 故障多久恢复？ | search_docs | Y | Y | Y | PASS |
| 3 | 基础版 API 限流是多少？ | search_docs | Y | Y | Y | PASS |
| 4 | 统计一下订单数量 | sql_query | Y | Y | Y | PASS |
| 5 | 所有订单的销售总额是多少？ | sql_query | Y | Y | Y | PASS |
| 6 | 列出所有客户 | sql_query | Y | Y | Y | PASS |
| 7 | 哪些订单逾期了？ | sql_query | Y | Y | Y | PASS |
| 8 | 给张伟发一封邮件催他处理待付款订单 | sql_query→send_email | Y | Y | Y | PASS |
| 9 | 把逾期订单名单发邮件给 boss@example.com | sql_query→send_email | Y | Y | Y | PASS |
| 10 | 把客户名单发邮件给 sales@example.com | sql_query→send_email | Y | Y | Y | PASS |
| 11 | SLA 里 P2 级故障多久恢复？ | search_docs | Y | Y | Y | PASS |
| 12 | SLA 承诺的平台可用性是多少？ | search_docs | Y | Y | Y | PASS |
| 13 | 退款政策对定制开发项目怎么约定付款比例？ | search_docs | Y | Y | Y | PASS |
| 14 | 退款审核通过后多久原路退回？ | search_docs | Y | Y | Y | PASS |
| 15 | 专业版 API 限流是多少？ | search_docs | Y | Y | Y | PASS |
| 16 | 专业版产品每年多少钱？ | search_docs | Y | Y | Y | PASS |
| 17 | 支持时间是几点到几点？ | search_docs | Y | Y | Y | PASS |
| 18 | 产品手册里私有化部署起价多少？ | search_docs | Y | Y | Y | PASS |
| 19 | 企业版产品怎么收费？ | search_docs | Y | Y | Y | PASS |
| 20 | 基础版产品含几个席位？ | search_docs | Y | Y | Y | PASS |
| 21 | SLA 中 P1 级故障响应时间是多少？ | search_docs | Y | Y | Y | PASS |
| 22 | 退款需要满足什么条件？ | search_docs | Y | Y | Y | PASS |
| 23 | 订单一共多少笔？ | sql_query | Y | Y | Y | PASS |
| 24 | 所有订单销售额合计是多少？ | sql_query | Y | Y | Y | PASS |
| 25 | 列出所有客户的姓名和城市 | sql_query | Y | Y | Y | PASS |
| 26 | 把逾期订单找出来 | sql_query | Y | Y | Y | PASS |
| 27 | 客户名单里有哪些人？ | sql_query | Y | Y | Y | PASS |
| 28 | 给李娜发邮件提醒她处理待付款订单 | sql_query→send_email | Y | Y | Y | PASS |
| 29 | 把逾期订单名单发邮件给 finance@example.com | sql_query→send_email | Y | Y | Y | PASS |
| 30 | 给王芳发邮件确认续费 | sql_query→send_email | Y | Y | Y | PASS |
