# T01 金额、折扣与费用

在 Python 3 中实现 `solution.quote(subtotal, discount_percent, delivery)`。成功返回仅包含 `subtotal`、`discount`、`net`、`shipping`、`service_fee`、`total` 的字典。每项均为无正号、无分组、保留两位小数的十进制字符串。允许标准库。

- **T01-R01 金额与验证**。subtotal 必须为字符串，匹配 ASCII `[0-9]{1,8}(\.[0-9]{1,2})?`，单位元。discount_percent 同样使用该格式，并且数值在 0 至 100 之间（含端点），单位百分比。delivery 仅接受字符串 `pickup` 或 `ship`。不修剪空白，不接受符号、科学计数法或数字对象。多个参数非法时，按 subtotal、discount_percent、delivery 的顺序抛出第一个 `ValueError`，其唯一参数分别为 `subtotal`、`discount_percent`、`delivery`。
- **T01-R02 折扣**。discount 为 subtotal × discount_percent ÷ 100，四舍五入至分，正数恰好半分时向上。net 为 subtotal 减已舍入的 discount。
- **T01-R03 配送**。pickup 免费。ship 按 net 判断，满 50.00 免费，否则收 5.00。
- **T01-R04 服务费**。按 net 的 2.5% 计算，四舍五入至分，恰好半分时向上。运费不计入计费基数。
- **T01-R05 总额**。total 为 net、shipping 与 service_fee 之和。subtotal 保留有效输入金额，统一输出两位小数。
