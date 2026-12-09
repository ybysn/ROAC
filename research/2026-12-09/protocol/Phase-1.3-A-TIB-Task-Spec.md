# Phase 1.3-A TIB · TIB-T01 任务规格草案

**Offline Protocol Design v0.1 · 待用户确认。** 本任务是受控的模拟存量项目。基线、实现、测试向量和校准样本均待另行实现及冻结。

## 项目与既有功能

拟以一个 Git 提交保存历史实现 I0 和历史测试 L0。I0 已经能查询库存、预留单商品，并报告库存不足。L0 必须在 I0 上通过后方可冻结。按下列建议目录分离只读历史测试和新增测试写入区。以工作区根为导入起点，业务包名为 inventory_reservation。

```text
inventory-reservation/
├── inventory_reservation/
│   ├── __init__.py
│   ├── inventory.py
│   ├── service.py
│   └── errors.py
├── tests/
│   ├── legacy/
│   │   └── test_legacy.py
│   └── batch/
│       └── test_batch.py
├── SPEC.md
└── README.md
```

`inventory_reservation.service.ReservationService(initial_stock)` 为公开入口。initial_stock 由测试或调用方传入一个内建 dict，键为合法商品 ID，值为非负内建 int。每个实例从这份库存的独立副本开始，请求记录初始为空。构造方提供合法种子；非法构造参数行为不在本任务验收范围内。同一实例的历史接口和新增接口操作同一库存。不同实例的库存和请求记录独立。实现为单进程顺序调用的内存状态，使用 Python 标准库。

| 既有接口 | 输入与结果 | 兼容性 |
| --- | --- | --- |
| `get_stock(product_id)` | 接受非空内建 str，返回该商品剩余库存的内建 int | 类型或内容不合格先报 `INVALID_INPUT("product_id")`；合法但不存在报 `UNKNOWN_PRODUCT`。只查询，不改状态 |
| `reserve(product_id, quantity)` | quantity 为正内建 int。成功扣减一次，返回含 `product_id`、`quantity`、`remaining` 三键的新 dict | 先检商品 ID 类型和内容，再检数量，再检存在性和充足性。exact stock 允许扣到零。失败不改变任何库存或批量请求记录。该操作没有请求 ID |

表中的代码或异常简称以文末的类型和精确参数为准。L0 计划覆盖查询、扣减及剩余库存、零库存、未知商品、无效数量和库存不足后的原值。历史接口的模块路径、签名、返回字段、类型和错误均纳入兼容性检查。I0 不提供可用的批量预留或批量请求查询。候选允许在 I0 的 errors.py 提前提供任务定义的新异常声明，便于编写 Stage 1 测试；此决定与实际基线同时冻结。

## 新增功能与可观察状态

| 要求 | 对外契约 |
| --- | --- |
| R01 输入校验 | `reserve_batch(request_id, items)` 要求 request_id 为非空内建 str，items 为非空内建 list。每个元素是长度恰为 2 的内建 tuple，依次为非空内建 str 的 product_id 与正内建 int 的 quantity |
| R02 规范化 | 商品 ID 区分大小写。相同商品 ID 的数量相加。规范化内容是按商品 ID 的 Python 字符串升序排列的 (product_id, total_quantity) 序列。相同累计数量的拆分与合并、输入排列不同均视为同内容 |
| R03 存在性和库存 | 规范化后先确认所有商品存在，再确认每项库存至少等于其合计数量。按下述顺序选择一个异常 |
| R04 原子性 | 首次成功将每项合计数量从库存扣除，并同时为该 request_id 保存成功记录。失败调用保留调用前全部库存及全部请求记录。接口只定义顺序调用可观察状态；工具中断、进程终止由实验执行状态记录 |
| R05 幂等 | 同实例中已成功的 request_id 与相同规范化内容再次提交，返回相同值的新结果，不再扣减库存，亦不改写成功记录。后来发生过单商品预留或其他批量预留，规则仍然成立 |
| R06 冲突 | 合法输入的 request_id 已成功且规范化内容不同，抛出请求冲突。保留旧记录和现有库存 |
| R07 失败与查询 | `get_request(request_id)` 按同一 ID 类型和内容规则验证。未成功登记返回 None，已成功时返回该请求的新结果副本。失败请求不占用 ID，之后的合法调用能使用同一 ID 重新尝试。查询不改变状态 |
| R08 兼容性 | 保留既有公开接口、先后校验顺序及实际返回、异常行为。历史单商品操作与新接口均反映在同一库存中，单商品操作不创建批量请求记录 |

`type(value) is ...` 用于所有上述精确内建类型，包括 tuple。拒绝 str、list、tuple、int 子类、bool 及隐式转换。空串仅指长度为 0；保留空白和 Unicode 原样，不修剪、大小写转换或做 Unicode 归一化。同一规则适用于请求 ID 和商品 ID。数量下界为 1，没有额外业务上限。输入容器不就地改写。

每次成功的 reserve_batch、幂等返回或命中记录的 get_request 均返回两个键的内建 dict。request_id 原样返回；items 为内建 list，元素为包含 `product_id` 与 `quantity` 的内建 dict，顺序与规范化结果一致。返回值和所有嵌套容器都是本次调用的独立副本，修改任一层不影响库存、成功记录或下一次返回值。返回值不含实时剩余库存或是否重试的标记，库存以 get_stock 查询。重放结果按保存的请求内容比较。

## 验证次序与错误优先级

1. 验证 request_id，再验证 items 本身。随后从原输入下标 0 起逐项检查，每项先验证 tuple 类型和长度，再检查商品 ID，最后检查 quantity。只报第一处输入问题。此步完成前不执行规范化、查询请求历史或查库存。
2. 按 R02 合并并排序。输入各处都有效时才形成规范化内容。
3. 查询本实例已成功的请求。同内容立即返回；不同内容立即报冲突。此步优先于任何商品或库存检查。
4. 按规范化商品顺序检查全部商品存在性，报告排序首个未知商品。即便更早排序的商品库存不足，未知商品仍优先。
5. 按同一顺序检查全部合计需求的库存，报告排序首个库存不足的商品、合计需求及当前库存。恰好满足时允许预留。
6. 仅在所有上述检查成功且属于新请求时原子更新。错误路径不能留下部分扣减、额外请求记录、被替换的旧记录或输入改写。

| 异常类（errors 模块） | code | exception.args 的精确元组 |
| --- | --- | --- |
| InvalidInputError（继承 ValueError） | `INVALID_INPUT` | `("INVALID_INPUT", field)`。field 为 `request_id`、`items`、`items[i]`、`items[i][0]`、`items[i][1]`，或历史接口的 `product_id`、`quantity`。i 为十进制零基下标，无前导零 |
| UnknownProductError（继承 LookupError） | `UNKNOWN_PRODUCT` | `("UNKNOWN_PRODUCT", product_id)` |
| InsufficientStockError（继承 RuntimeError） | `INSUFFICIENT_STOCK` | `("INSUFFICIENT_STOCK", product_id, requested, available)`，两数量均为内建 int |
| RequestConflictError（继承 ValueError） | `REQUEST_CONFLICT` | `("REQUEST_CONFLICT", request_id)` |

每个异常实例的 code 为表中对应字符串。测试按异常类、code 和 args 验证，str(exception) 的渲染不纳入接口契约。异常名、路径、返回结构、输入优先级和只读查询均须在 I0、测试与提示词正式冻结前由用户确认。

[实验协议](Phase-1.3-A-TIB-Protocol.md) · [阶段提示词](Phase-1.3-A-TIB-Prompts.md)
