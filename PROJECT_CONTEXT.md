# Amazon 缺货记录工具：项目上下文与开发交接

> 用途：在新会话中先阅读本文件，再继续开发。本文不包含 Cookie、Token 或其他真实会话凭证。

## 1. 项目目标

开发一个可运行在 macOS 和 Windows 的本地桌面工具。用户每天手动启动工具，通过 Amazon Seller Central 日本站的库存接口查询 SKU（支持模糊关键词），识别库存为 `0` 的 SKU，并更新断货记录 Excel。

首版只做只读库存查询和本地 Excel 更新；不修改 Amazon 后台任何商品数据。

## 2. 已确认的产品需求

- **不需要定时任务**：用户每天手动启动和运行。
- **不做浏览器自动化登录**：用户在浏览器中自行登录后，手工复制会话信息。
- **只读会话**：用户将 Cookie（及需要时的 Anti-CSRF Token）粘贴到工具；工具只在内存中使用，不写入浏览器、不持久化、不自动刷新。
- **会话校验优先**：启动后先检查会话状态；未验证或验证失败时，SKU 查询及 Excel 更新功能必须禁用。
- **跨平台**：开发环境为 macOS，后续需打包为 Windows 可执行程序；不得依赖 macOS 专属路径或系统行为。
- **先预览、后写入**：查询后先展示库存和 Excel 变更预览，由用户确认后才写入表格。

## 3. 推荐技术栈和目录建议

推荐：

- Python 3.11+
- PySide6：跨平台原生桌面界面
- `requests`：HTTP / GraphQL 请求
- `openpyxl`：读取、备份和更新 Excel
- `PyInstaller`：分别打包 macOS 与 Windows 版本

建议目录：

```text
amazon缺货工具/
├── src/
│   ├── app.py
│   ├── amazon_client.py
│   ├── session_service.py
│   ├── inventory_service.py
│   ├── stockout_service.py
│   └── excel_service.py
├── tests/
├── data/                 # 可选：本地 SQLite / 运行元数据；不要存 Cookie
├── logs/                 # 脱敏日志
├── backups/              # Excel 写入前的备份
├── requirements.txt
└── PROJECT_CONTEXT.md
```

所有业务路径用 `pathlib.Path` 和相对项目路径处理；Excel 路径由用户在界面中选择。

## 4. 界面和状态流

顶部固定状态栏：

```text
未检查
验证中
已登录（只读）
Cookie 或 Token 已失效
接口异常
```

初版页面：

```text
[Amazon 状态栏]

Cookie 输入框（密码样式显示）
Anti-CSRF Token 输入框（密码样式显示）
[验证会话] [清空]

SKU / 模糊关键词输入框
[查询]

库存结果表格
[预览 Excel 变更] [确认更新 Excel]
```

工作流：

```text
启动工具
  → 仅显示会话输入区域；查询与写表功能禁用
  → 用户粘贴 Cookie / Token
  → 点击“验证会话”
  → 成功：显示“已登录（只读）”，解锁查询
  → 输入 SKU 或模糊关键词并查询
  → 显示匹配 SKU 与库存结果
  → 预览新增 / 持续 / 已恢复的断货变更
  → 用户确认后，备份并更新 Excel
```

> 说明：当前抓包表明请求依赖 `Cookie` 及 `anti-csrftoken-a2z`。虽然产品上称为“Cookie 登录”，实际 UI 应支持两项输入；如果只粘贴 Cookie 请求返回 `401` / `403`，提示补充 Token。

## 5. 安全边界

- 不在日志、异常信息、界面提示、数据库或配置文件输出或保存完整 Cookie / Token。
- 验证成功、失败、关闭窗口时均清空输入框和内存会话对象。
- 不使用历史聊天附件中的真实凭证进行自动测试；由用户在本地运行的界面中手动粘贴新的凭证。
- 用户此前提供的 cURL 含完整会话信息；仅作请求结构参考。建议用户测试后在 Amazon 后台退出并重新登录，使旧会话失效。

## 6. Amazon 接口契约

### 6.1 地址与方式

```text
POST https://sellercentral-japan.amazon.com/myinventory/gql
```

### 6.2 最小请求头（待本地实测）

```text
Content-Type: application/json
Accept: application/json
Origin: https://sellercentral-japan.amazon.com
Referer: https://sellercentral-japan.amazon.com/myinventory/inventory
Cookie: <用户粘贴>
anti-csrftoken-a2z: <用户粘贴>
User-Agent: <常规桌面浏览器 UA>
```

通常不需要带：`priority`、`sec-ch-ua*`、`sec-fetch-*`、`accept-language`。

### 6.3 GraphQL 查询

原始浏览器请求带了价格、图片、操作动作等大量无关字段。**不能完全删除 `query`**，因为 GraphQL 服务端需要它决定返回字段；应使用下方精简查询。

```graphql
query getListingsV2(
  $pagination: PaginationInput,
  $searchTerm: SearchTerm,
  $multiSelectFilters: [MultiSelectFilter],
  $sortRequest: SortRequest
) {
  listingsV2(
    pagination: $pagination
    usecase: MANAGE_INVENTORY_VIEW
    searchTerm: $searchTerm
    multiSelectFilters: $multiSelectFilters
    sortRequest: $sortRequest
    features: ["EML_CDQ_ENABLED"]
  ) {
    listings {
      coreListingFields {
        sku
        asin
        fulfillmentChannel
      }
      availability {
        quantity
        isQuantityInfinite
        inventoryAvailability
        availabilities {
          quantity
          fulfillmentChannelName
          isFulfilledByAmazon
        }
      }
    }
    count
  }
}
```

首轮实现需要先实测此精简查询是否被接口接受。若接口报 GraphQL 字段或参数错误，逐项补回必要字段；不要回退到原始超长查询，除非临时诊断。

### 6.4 变量模板

```json
{
  "pagination": { "from": 0, "size": 250 },
  "sortRequest": { "key": "CREATE_DATE", "order": "DESCENDING" },
  "searchTerm": { "term": "bian03-7917", "fields": ["ALL"] },
  "multiSelectFilters": [
    { "key": "LISTING_STATUS", "values": ["All"] },
    { "key": "FULFILLMENT", "values": ["AllChannels"] },
    { "key": "CONDITION", "values": [] }
  ]
}
```

`searchTerm.term` 替换为用户输入的 SKU 或模糊关键词。一次查询可能返回多个 `listings`，必须逐条处理。

## 7. 响应解析与断货规则

样例 SKU `bian03-7917` 的库存值 `746` 来源：

```text
data.listingsV2.listings[].availability.quantity
```

需要读取的字段：

| 用途 | JSON 路径 |
|---|---|
| SKU | `coreListingFields.sku` |
| ASIN | `coreListingFields.asin` |
| 履约方式 | `coreListingFields.fulfillmentChannel` |
| 当前库存 | `availability.quantity` |
| 是否无限库存 | `availability.isQuantityInfinite` |
| 库存状态 | `availability.inventoryAvailability` |
| 分渠道库存 | `availability.availabilities[].quantity` |

不要从 `actions[].queryParams` 的 `quantity.0` 取库存；它只是某个“转 FBA”操作的页面参数。

推荐初版断货判断：

```python
is_out_of_stock = (
    availability.get("isQuantityInfinite") is not True
    and availability.get("quantity") == 0
)
```

异常不能误判为断货：

- HTTP `401` / `403`：Cookie 或 Token 无效/过期
- HTTP `429`：限流
- 网络超时 / 非 JSON 响应：接口或网络错误
- GraphQL `errors` 非空：请求或字段已变更
- `listings` 为空：没有匹配 SKU，不是断货
- `quantity` 缺失或非数字：显示“库存未知”，不写 Excel

后续需要用 FBA SKU 再核实 `availability.quantity` 的业务含义；当前样例为 `MFN`。如果业务定义要求按某个履约渠道判断，应以 `availabilities` 的对应渠道数量为准。

## 8. Excel 规则

已有模板（开发时由用户选择路径）：

```text
/Users/luping/Desktop/断货记录表.xlsx
```

工作表：`断货记录`

字段：

| 列 | 字段 |
|---|---|
| A | SKU |
| B | 断货起始日期 |
| C | 结束日期 |
| D | 本次断货天数（已有公式） |
| E | 备注 |

现有 D 列公式示例：

```excel
=IF(B3="","",IF(C3="",TODAY()-B3+1,C3-B3+1))
```

更新规则：

1. **新断货**：当日库存为 0，且该 SKU 不存在“结束日期为空”的记录，新增一行：SKU、今日断货起始日期、结束日期为空、备注可填“自动检测”。
2. **持续断货**：当日库存仍为 0，且已有结束日期为空的记录，不新增行。
3. **库存恢复**：当日库存大于 0，且已有结束日期为空的记录，将结束日期填为今天。
4. **查询失败/未匹配**：只显示/写脱敏日志，绝不修改断货表。
5. **同日重复运行**：必须幂等，不能重复添加同一断货事件。
6. 写入前自动复制原 Excel 到 `backups/`；保留原样式、合并单元格和 D 列公式。

## 9. 建议开发顺序

1. 初始化 Python / PySide6 项目和依赖。
2. 实现会话输入、内存会话对象、脱敏日志、状态栏和控件解锁逻辑。
3. 实现 Amazon GraphQL 客户端：请求构建、状态验证、错误分类。
4. 先用用户在本机粘贴的凭证测试精简 GraphQL 请求，再固定最终请求体。
5. 实现 SKU / 模糊关键词查询、响应解析和库存结果表格。
6. 实现 Excel 读取、变更预览、备份和确认写入。
7. 补充单元测试：响应解析、断货状态流转、Excel 幂等更新。
8. macOS 验收后，使用 PyInstaller 构建 Windows `.exe` 并在 Windows 测试。

## 10. 原始抓包参考（不可输出或使用真实凭证）

- 响应样例：`/Users/luping/.codex/attachments/ed5a1c47-1053-48e3-b903-d4fead883816/pasted-text.txt`
- GraphQL 请求体：`/Users/luping/.codex/attachments/46963d9d-aefc-4f1a-8156-c04ce711cf4b/pasted-text.txt`
- 完整 cURL：`/Users/luping/.codex/attachments/4901f59f-c65d-470b-9f29-30745c8829ab/pasted-text.txt`

