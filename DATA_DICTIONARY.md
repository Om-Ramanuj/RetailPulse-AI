# RetailPulse AI — Data Dictionary

## Canonical Sales Schema
| Canonical Field | Required | Type | Description | Common Header Aliases |
|---|---|---|---|---|
| `transaction_id` | Optional | string | Invoice / receipt / order identifier | `invoice`, `invoiceno`, `order_id`, `receipt`, `txn_id`, `bill_no` |
| `transaction_datetime` | **Required** | datetime / date | Transaction timestamp or date | `date`, `sales_date`, `invoicedate`, `order_date`, `timestamp`, `transaction_time` |
| `sku_id` | Optional* | string | Product SKU / stock code | `sku`, `stockcode`, `item_code`, `product_id`, `code`, `barcode` |
| `product_name` | **Required** | string | Human-readable item description | `product`, `description`, `item`, `item_name`, `product_description`, `sku_name` |
| `category` | Optional | string | Product category / department | `category`, `dept`, `department`, `group`, `product_category`, `class` |
| `quantity` | **Required** | numeric | Units sold (negative values flagged as possible returns) | `qty`, `quantity`, `units`, `units_sold`, `sold_qty`, `volume` |
| `unit_price` | **Required** | numeric | Selling price per unit | `price`, `unitprice`, `unit_price`, `rate`, `selling_price`, `amount_per_unit` |
| `discount_amount` | Optional | numeric | Line-level discount amount | `discount`, `disc`, `discount_amount`, `markdown`, `rebate` |
| `store_id` | Optional | string | Single-retailer branch identifier | `store`, `store_id`, `branch`, `location`, `outlet` |

*If `sku_id` is absent, a deterministic normalized slug is derived from `product_name` and flagged in the cleaning report.

## Canonical Purchase Cost Schema (Profit Intelligence)
| Field | Required | Type | Description |
|---|---|---|---|
| `purchase_date` | **Required** | date | Supplier invoice date |
| `supplier_invoice` | Optional | string | Supplier invoice number |
| `sku_id` | Optional | string | Product SKU matching sales data |
| `product_name` | **Required** | string | Item description |
| `quantity_purchased` | **Required** | numeric | Units purchased (negative values flagged as purchase returns) |
| `unit_cost` | **Required** | numeric | Cost per unit paid to supplier |
| `supplier_name` | Optional | string | Supplier name |
