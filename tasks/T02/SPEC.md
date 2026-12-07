# T02 CSV 清洗及转换

实现 `solution.clean_csv(data: bytes) -> dict`，使用标准库。成功返回 `{"rows": [...], "errors": [...]}`，不读取或写入文件。

- **T02-R01 编码与表头**。仅接受 bytes（其他类型抛出 `ValueError("INPUT")`）。严格解码 UTF-8，文件开头可有一个 BOM。解码失败抛出 `ValueError("ENCODING")`。第一物理行须经 CSV 解析为三个字段 `id,name,amount`，按此顺序且区分大小写；空文件、无效 CSV 或其他表头抛出 `ValueError("HEADER")`。
- **T02-R02 物理行与结构**。支持 LF、CRLF 或 CR 换行。第一行编号为 1。忽略只含 ASCII 空格或制表符的空数据行，但仍计入行号。每个非空数据行恰为一条受 Python `csv.reader(..., strict=True)` 规则约束的逗号分隔记录，允许带引号的逗号和双写引号。一个字段不得跨物理行。解析失败或列数不为 3 时记录 `CSV`。
- **T02-R03 字段**。各字段去除两端 ASCII 空格和制表符。id 匹配 ASCII `[A-Za-z0-9_-]{1,16}`，输出大写；name 非空，保留内部字符与大小写；amount 匹配 ASCII `[0-9]{1,6}`，输出整数。非法字段依次报告 `ID`、`NAME`、`AMOUNT`。
- **T02-R04 重复与顺序**。以规范化 id 判重，只保留第一条通过校验的记录，后续有效同 id 记录报 `DUPLICATE`。rows 按规范化 id 以 Python 字符串升序排列。每条记录为 `{"id": str, "name": str, "amount": int}`。
- **T02-R05 错误**。每条被拒绝的数据行只报告第一个错误，优先级为 CSV、ID、NAME、AMOUNT、DUPLICATE。errors 按物理行号升序，每项为 `{"line": int, "code": str}`。空结果返回空列表。
