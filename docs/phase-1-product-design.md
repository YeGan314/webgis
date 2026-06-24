# WebGIS 数据治理与发布平台：第一阶段产品设计

版本：v0.1  
日期：2026-06-23  
阶段：第一阶段 MVP  
目标：跑通“上传 -> 预检 -> 标注 -> 入库 -> 发布 -> Agent 可浏览/统计”的闭环

## 1. 产品定位

第一阶段不是做一个通用数据库客户端，也不是替代 GeoServer 管理后台，而是做一个面向 WebGIS 平台的数据治理入口。

核心原则：

- 数据先进入平台目录，再进入数据库或文件存储。
- 空间矢量数据优先入 PostGIS，再发布到 GeoServer 和 Martin。
- 文档、空间数据、结构化表统一纳入资源目录。
- 数据必须经过元数据和字段标注，才能开放给 Agent 使用。
- Agent 不直接访问数据库，不直接拼 GeoServer 地址，只调用平台注册过的数据能力。

第一阶段闭环：

```text
上传数据
  -> 自动识别与质量检查
  -> 元数据标注
  -> 字段标注
  -> 入库 PostGIS / 文件存储
  -> 发布 GeoServer / Martin
  -> 注册服务目录
  -> 允许 Agent 浏览、统计、分析
```

## 2. 第一阶段范围

### 2.1 必做范围

- 用户登录与基础角色权限。
- 数据资源目录。
- 空间数据上传和入库。
- 结构化数据上传和入库。
- 文档上传和解析登记。
- 数据质量检查。
- 数据集级元数据标注。
- 字段级标注。
- PostGIS 入库记录管理。
- GeoServer 发布 WMS/WFS。
- Martin 发布 MVT。
- Agent 可用开关与工具注册。
- Agent 浏览数据、查看元信息、基础统计。
- 任务中心和操作日志。

### 2.2 暂缓范围

- 复杂组织架构和多租户。
- 完整知识图谱可视化。
- 高级空间分析模型。
- 自动样式推荐。
- 审批流引擎。
- 大规模文档 RAG 知识库。
- 三维数据管理。
- 细粒度行级权限。

### 2.3 第一阶段成功标准

- 可以上传一个 Shapefile ZIP 或 GeoJSON。
- 系统能识别字段、几何类型、坐标系、空间范围。
- 用户能补充数据集标注和字段标注。
- 数据能进入 PostGIS，并创建空间索引。
- 数据能发布为 GeoServer WMS/WFS。
- 数据能通过 Martin 作为 MVT 被地图浏览。
- Agent 能搜索该数据、加载图层、做基础统计并返回结果说明。

## 3. 用户角色与权限

第一阶段需要考虑角色权限，但不必过度复杂。建议先采用 RBAC：用户、角色、权限三层。

### 3.1 角色定义

| 角色 | 定位 | 主要能力 |
|---|---|---|
| 平台管理员 | 管理系统配置和账号 | 用户管理、角色权限、服务配置、全部资源管理 |
| 数据管理员 | 管理数据生命周期 | 上传、标注、入库、发布、下线、查看任务 |
| 数据审核员 | 控制数据开放质量 | 查看数据、审核标注、允许发布、允许 Agent 使用 |
| 业务分析用户 | 使用已发布数据 | 浏览地图、查看统计、导出允许的数据 |
| Agent 用户 | 通过自然语言使用数据 | 搜索数据、加载图层、执行授权统计 |
| 只读访客 | 查看公开资源 | 查看公开目录和公开服务 |

### 3.2 权限点

| 权限编码 | 权限说明 |
|---|---|
| data.upload | 上传数据 |
| data.view | 查看数据资源 |
| data.edit_metadata | 编辑元数据 |
| data.edit_fields | 编辑字段标注 |
| data.ingest | 执行入库 |
| data.delete | 删除数据资源 |
| service.publish | 发布服务 |
| service.offline | 下线服务 |
| agent.enable_dataset | 允许数据被 Agent 使用 |
| agent.use | 使用 Agent 问答和分析 |
| task.view | 查看任务 |
| task.retry | 重试任务 |
| audit.view | 查看审计日志 |
| system.manage_users | 用户角色管理 |
| system.manage_settings | 系统配置管理 |

### 3.3 权限设计建议

第一阶段至少要限制三件事：

- 不是所有人都能发布服务。
- 不是所有已发布数据都能被 Agent 调用。
- 敏感字段默认不能被 Agent 查询和统计。

## 4. 核心业务对象

### 4.1 资源类型

| 类型 | 示例 | 第一阶段处理方式 |
|---|---|---|
| vector | Shapefile、GeoJSON、GeoPackage | 入 PostGIS，发布 GeoServer/Martin |
| raster | GeoTIFF、COG | 文件存储，登记元数据，可发布 GeoServer Coverage |
| table | CSV、Excel、业务表 | 入 PostgreSQL，可转点图层 |
| document | PDF、Word、Markdown | 文件存储，解析文本，关联数据集 |
| service | WMS、WFS、MVT | 登记服务元数据 |

### 4.2 状态机

数据资源状态：

```text
draft
  -> uploaded
  -> checked
  -> annotated
  -> ingested
  -> published
  -> agent_enabled
```

异常状态：

```text
check_failed
ingest_failed
publish_failed
offline
archived
```

### 4.3 发布前置条件

允许发布到 GeoServer / Martin 前必须满足：

- 文件或数据表已通过质量检查。
- 数据集名称、来源、分类、空间范围已填写。
- 至少一个可展示标题字段已标注。
- 空间数据已入库 PostGIS。
- 几何字段和 SRID 已确认。

允许 Agent 使用前必须满足：

- 数据摘要完整。
- 关键字段含义完整。
- 敏感字段已标识。
- 至少选择一个 Agent 可用能力。
- 已存在可访问的服务或查询工具。

## 5. 功能模块设计

### 5.1 数据资源目录

目标：统一展示平台内所有数据、文档、服务和分析结果。

功能：

- 资源列表。
- 关键词搜索。
- 类型筛选：空间、栅格、结构化、文档、服务。
- 状态筛选：待标注、已入库、已发布、Agent 可用。
- 质量筛选：通过、警告、阻断。
- 空间范围筛选。
- 时间范围筛选。
- 资源详情入口。
- 快捷操作：标注、入库、发布、下线、允许 Agent 使用。

列表字段：

- 资源名称。
- 资源类型。
- 数据状态。
- 发布状态。
- Agent 状态。
- 质量评分。
- 所属人。
- 更新时间。

### 5.2 数据上传与预检

目标：把文件变成可治理的数据资源。

支持格式：

- Shapefile ZIP。
- GeoJSON。
- GeoPackage。
- CSV。
- Excel。
- GeoTIFF。
- COG。
- PDF。
- Word。
- Markdown。

上传后自动识别：

- 文件类型。
- 文件大小。
- 编码。
- 坐标系。
- 几何类型。
- 空间范围。
- 字段列表。
- 字段类型。
- 样例记录。
- 时间字段候选。
- 经纬度字段候选。

检查结果分级：

- 阻断：不能入库或发布。
- 警告：可以继续，但需要确认。
- 建议：系统推荐优化项。

### 5.3 元数据标注

目标：让数据能被人和 Agent 理解。

数据集级标注：

- 中文名称。
- 简介。
- 数据来源。
- 业务分类。
- 关键词。
- 数据类型。
- 几何类型。
- 坐标系。
- 空间范围。
- 时间范围。
- 更新频率。
- 权限级别。
- 负责人。
- 是否允许下载。
- 是否允许 Agent 使用。

### 5.4 字段标注

目标：控制字段是否可查、可筛、可统计、可给 Agent 使用。

字段级标注：

- 字段名。
- 中文名。
- 字段类型。
- 业务含义。
- 单位。
- 示例值。
- 枚举值。
- 是否展示。
- 是否可查询。
- 是否可过滤。
- 是否可统计。
- 是否可分组。
- 是否可排序。
- 敏感级别。

字段敏感级别：

- public：可公开展示。
- internal：登录用户可见。
- sensitive：仅授权角色可见。
- blocked：Agent 和普通用户不可见。

### 5.5 PostGIS 入库管理

目标：把可分析、可发布的空间数据沉淀到数据库。

入库配置：

- 目标 schema。
- 目标表名。
- 写入模式：新建、覆盖、追加。
- 主键策略。
- 几何字段名。
- SRID。
- 是否创建空间索引。
- 是否创建常用字段索引。

入库结果：

- 记录数量。
- 成功数量。
- 失败数量。
- 目标表。
- 空间索引状态。
- 错误日志。

### 5.6 服务发布中心

目标：统一管理 GeoServer 和 Martin 发布。

GeoServer 发布：

- 创建 workspace。
- 创建 PostGIS datastore。
- 发布 feature type。
- 设置 native bbox 和 lat/lon bbox。
- 绑定默认样式。
- 启用 WMS。
- 启用 WFS。
- 刷新缓存。
- 下线服务。

Martin 发布：

- 注册 PostGIS 表。
- 设置 source id。
- 设置 geometry 字段。
- 设置 min zoom / max zoom。
- 配置可见字段。
- 生成 MVT 地址。

服务发布记录：

- 服务类型。
- 服务地址。
- 图层名。
- 发布时间。
- 发布人。
- 当前状态。
- 错误信息。

### 5.7 Agent 浏览与统计

目标：让 Agent 在授权范围内浏览、统计、分析数据。

第一阶段 Agent 能力：

- 搜索数据资源。
- 查看数据说明。
- 查看字段解释。
- 构建地图图层。
- 加载 WMS 图层。
- 加载 MVT 图层。
- 查询记录数量。
- 按字段分组统计。
- 按区域做空间过滤统计。
- 生成简单图表。

Agent 工具示例：

| 工具 | 说明 |
|---|---|
| search_data_catalog | 搜索数据资源 |
| get_dataset_metadata | 查看数据集元数据 |
| get_field_dictionary | 查看字段解释 |
| build_map_layer | 生成地图图层配置 |
| query_dataset_count | 查询记录数量 |
| group_by_field | 按字段分组统计 |
| spatial_filter_stats | 按区域空间过滤统计 |

Agent 调用约束：

- 只能访问 agent_enabled=true 的数据集。
- 只能使用 allow_agent=true 的字段。
- 不能直接生成 SQL 给前端执行。
- 不能访问未授权服务地址。
- 每次调用都写入审计日志。

### 5.8 任务中心

目标：管理异步任务和长耗时操作。

任务类型：

- 文件解析。
- 质量检查。
- 数据入库。
- 文档解析。
- GeoServer 发布。
- Martin 注册。
- Agent 统计任务。

任务状态：

- pending。
- running。
- success。
- failed。
- canceled。

功能：

- 查看任务列表。
- 查看任务详情。
- 查看进度。
- 查看日志。
- 失败重试。
- 取消任务。

### 5.9 审计日志

目标：保证数据生命周期可追溯。

审计事件：

- 上传文件。
- 修改标注。
- 入库数据。
- 发布服务。
- 下线服务。
- 开启 Agent 使用。
- Agent 调用数据。
- 下载文件。
- 删除资源。

## 6. 页面原型

### 6.1 数据资源目录

![数据资源目录](./mockups/phase1-01-resource-catalog.png)

页面用途：

- 快速查看所有资源状态。
- 发现待处理数据。
- 进入标注、入库、发布流程。

关键组件：

- 左侧导航。
- 顶部搜索。
- 资源类型 Tab。
- 状态筛选。
- KPI 卡片。
- 资源列表。
- 右侧地图预览和任务摘要。

### 6.2 上传入库向导

![上传入库向导](./mockups/phase1-02-upload-ingest.png)

页面用途：

- 引导用户上传文件。
- 展示系统自动识别结果。
- 决定是否可以进入标注和入库。

关键组件：

- 五步向导。
- 文件上传区。
- 质量检查面板。
- 字段预览表。
- 地图范围预览。
- 入库操作按钮。

### 6.3 数据标注中心

![数据标注中心](./mockups/phase1-03-metadata-annotation.png)

页面用途：

- 完成数据集级标注。
- 完成字段级标注。
- 判断是否允许发布和 Agent 使用。

关键组件：

- 数据集基础信息表单。
- 标注完整度。
- 质量提示。
- 字段标注表格。
- 敏感字段控制。
- Agent 可用开关。

### 6.4 服务发布与 Agent 分析

![服务发布与 Agent 分析](./mockups/phase1-04-publish-agent-analysis.png)

页面用途：

- 发布 GeoServer / Martin 服务。
- 预览图层。
- 验证 Agent 是否能浏览和统计。

关键组件：

- 发布流水线。
- WMS/WFS/MVT 地址。
- 地图预览。
- 样式和图例。
- Agent 对话面板。
- 统计图表。
- 调用审计。

## 7. 数据库设计

数据库采用 PostgreSQL + PostGIS。业务表建议放在 `app` schema，入库空间数据可放在 `gis` schema，审计和任务可放在 `ops` schema。

```sql
CREATE SCHEMA IF NOT EXISTS app;
CREATE SCHEMA IF NOT EXISTS gis;
CREATE SCHEMA IF NOT EXISTS ops;
```

### 7.1 用户与权限

#### app.users

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 用户 ID |
| username | text unique | 登录名 |
| display_name | text | 显示名 |
| email | text | 邮箱 |
| password_hash | text | 密码哈希 |
| status | text | active/disabled |
| created_at | timestamptz | 创建时间 |
| updated_at | timestamptz | 更新时间 |

#### app.roles

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 角色 ID |
| code | text unique | 角色编码 |
| name | text | 角色名称 |
| description | text | 描述 |

#### app.permissions

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 权限 ID |
| code | text unique | 权限编码 |
| name | text | 权限名称 |
| module | text | 所属模块 |

#### app.user_roles

| 字段 | 类型 | 说明 |
|---|---|---|
| user_id | uuid FK | 用户 ID |
| role_id | uuid FK | 角色 ID |

#### app.role_permissions

| 字段 | 类型 | 说明 |
|---|---|---|
| role_id | uuid FK | 角色 ID |
| permission_id | uuid FK | 权限 ID |

### 7.2 数据资源目录

#### app.data_resources

统一资源主表，空间数据、结构化数据、文档、服务都先进入这里。

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 资源 ID |
| resource_code | text unique | 资源编码 |
| name | text | 资源名称 |
| resource_type | text | vector/raster/table/document/service |
| summary | text | 简介 |
| business_category | text | 业务分类 |
| keywords | text[] | 关键词 |
| owner_id | uuid | 负责人 |
| source_org | text | 数据来源单位 |
| permission_level | text | public/internal/sensitive |
| lifecycle_status | text | draft/uploaded/checked/annotated/ingested/published/offline |
| quality_status | text | unchecked/pass/warn/block |
| publish_status | text | unpublished/publishing/published/failed/offline |
| agent_enabled | boolean | 是否允许 Agent 使用 |
| created_by | uuid | 创建人 |
| created_at | timestamptz | 创建时间 |
| updated_at | timestamptz | 更新时间 |

索引：

- resource_type。
- lifecycle_status。
- publish_status。
- agent_enabled。
- keywords GIN。

约束：

- `resource_code` 唯一。
- `resource_type` 限定为 `vector/raster/table/document/service/map/analysis_result`。
- `permission_level` 限定为 `public/internal/sensitive/private`。
- `agent_enabled=true` 前必须完成关键标注，并且至少存在一个可用 Agent 工具配置。

#### app.dataset_metadata

| 字段 | 类型 | 说明 |
|---|---|---|
| resource_id | uuid PK/FK | 资源 ID |
| dataset_type | text | vector/raster/table/document |
| geometry_type | text | Point/LineString/Polygon/Mixed |
| srid | integer | 坐标系 |
| bbox | geometry(Polygon, 4326) | 空间范围 |
| time_start | timestamptz | 时间开始 |
| time_end | timestamptz | 时间结束 |
| update_frequency | text | 更新频率 |
| table_schema | text | 入库 schema |
| table_name | text | 入库表名 |
| geom_column | text | 几何字段 |
| row_count | bigint | 记录数 |
| file_count | integer | 文件数 |
| storage_uri | text | 原始文件存储位置 |
| metadata_completeness | numeric | 标注完整度 |
| extra_metadata | jsonb | 扩展元数据 |

空间索引：

```sql
CREATE INDEX idx_dataset_metadata_bbox
ON app.dataset_metadata
USING GIST (bbox);
```

#### app.resource_files

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 文件 ID |
| resource_id | uuid FK | 资源 ID |
| original_name | text | 原始文件名 |
| storage_uri | text | 存储路径 |
| file_type | text | zip/geojson/tif/pdf/docx/xlsx |
| mime_type | text | MIME |
| size_bytes | bigint | 文件大小 |
| checksum | text | 文件校验值 |
| is_primary | boolean | 是否主文件 |
| parse_status | text | pending/running/success/failed |
| parse_result | jsonb | 文件解析摘要 |
| created_at | timestamptz | 创建时间 |

### 7.3 字段标注

#### app.dataset_fields

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 字段 ID |
| resource_id | uuid FK | 资源 ID |
| field_name | text | 原字段名 |
| alias_name | text | 中文名 |
| data_type | text | 字段类型 |
| business_meaning | text | 业务含义 |
| unit | text | 单位 |
| sample_values | jsonb | 示例值 |
| enum_group | text | 枚举组 |
| is_geometry | boolean | 是否几何字段 |
| is_time | boolean | 是否时间字段 |
| is_display | boolean | 是否展示 |
| is_queryable | boolean | 是否可查询 |
| is_filterable | boolean | 是否可过滤 |
| is_statistical | boolean | 是否可统计 |
| is_groupable | boolean | 是否可分组 |
| is_sortable | boolean | 是否可排序 |
| allow_agent | boolean | 是否允许 Agent 使用 |
| sensitivity_level | text | public/internal/sensitive/blocked |
| sort_order | integer | 排序 |

约束：

- 同一个资源下 `field_name` 唯一。
- `sensitivity_level` 限定为 `public/internal/sensitive/blocked`。
- `allow_agent=true` 时，字段不能是 `sensitive/blocked`，除非后续做更细粒度授权。

#### app.enum_values

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 枚举 ID |
| enum_group | text | 枚举组 |
| value_code | text | 原始值 |
| value_name | text | 显示名 |
| description | text | 说明 |
| sort_order | integer | 排序 |

### 7.4 质量检查

#### app.quality_checks

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 检查批次 ID |
| resource_id | uuid FK | 资源 ID |
| task_id | uuid FK | 任务 ID |
| overall_status | text | pass/warn/block |
| score | numeric | 质量评分 |
| checked_at | timestamptz | 检查时间 |

#### app.quality_check_items

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 检查项 ID |
| check_id | uuid FK | 检查批次 |
| severity | text | block/warn/suggest |
| item_code | text | 检查项编码 |
| message | text | 问题说明 |
| detail | jsonb | 详细信息 |
| fixed | boolean | 是否已处理 |

建议第一阶段内置检查项：

- 文件完整性。
- 坐标系识别。
- 几何合法性。
- 空几何。
- 字段类型识别。
- 编码识别。
- 重复记录。
- 空间范围异常。
- 时间字段解析。

### 7.5 入库记录

#### app.ingest_jobs

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 入库 ID |
| resource_id | uuid FK | 资源 ID |
| task_id | uuid FK | 任务 ID |
| target_schema | text | 目标 schema |
| target_table | text | 目标表 |
| write_mode | text | create/overwrite/append |
| geom_column | text | 几何字段 |
| srid | integer | SRID |
| row_count | bigint | 总数 |
| success_count | bigint | 成功数 |
| failed_count | bigint | 失败数 |
| status | text | pending/running/success/failed |
| import_options | jsonb | 入库参数 |
| field_mapping | jsonb | 字段映射 |
| started_at | timestamptz | 开始时间 |
| finished_at | timestamptz | 完成时间 |
| error_message | text | 错误 |

### 7.6 服务发布

#### app.service_endpoints

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 服务 ID |
| resource_id | uuid FK | 资源 ID |
| service_type | text | geoserver_wms/geoserver_wfs/martin_mvt |
| service_name | text | 服务名称 |
| workspace | text | GeoServer workspace |
| datastore | text | GeoServer datastore |
| layer_name | text | 图层名 |
| endpoint_url | text | 服务地址 |
| internal_url | text | 内部地址 |
| capabilities_url | text | 能力文档地址 |
| config | jsonb | 发布配置 |
| status | text | publishing/published/failed/offline |
| published_by | uuid | 发布人 |
| published_at | timestamptz | 发布时间 |
| error_message | text | 错误 |

#### app.layer_styles

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 样式 ID |
| resource_id | uuid FK | 资源 ID |
| name | text | 样式名称 |
| style_type | text | simple/category/choropleth/raster |
| config | jsonb | 样式配置 |
| sld_body | text | SLD 内容 |
| is_default | boolean | 是否默认 |
| created_at | timestamptz | 创建时间 |

约束：

- 同一个资源最多一个默认样式。
- GeoServer 发布前至少需要一个默认样式；第一阶段可以由系统自动生成简单样式。

### 7.7 Agent 工具注册

#### app.agent_tools

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 工具 ID |
| code | text unique | 工具编码 |
| name | text | 工具名称 |
| description | text | 描述 |
| input_schema | jsonb | 参数 schema |
| output_schema | jsonb | 输出 schema |
| enabled | boolean | 是否启用 |

#### app.dataset_agent_tools

| 字段 | 类型 | 说明 |
|---|---|---|
| resource_id | uuid FK | 资源 ID |
| tool_id | uuid FK | 工具 ID |
| enabled | boolean | 是否允许 |
| config | jsonb | 工具配置 |

约束：

- `(resource_id, tool_id)` 唯一。
- 只有 `data_resources.agent_enabled=true` 的资源才允许被 Agent 工具使用。

#### app.agent_call_logs

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 调用 ID |
| user_id | uuid | 用户 ID |
| resource_id | uuid | 资源 ID |
| tool_code | text | 工具编码 |
| input | jsonb | 输入 |
| output_summary | jsonb | 输出摘要 |
| status | text | success/failed |
| duration_ms | integer | 耗时 |
| created_at | timestamptz | 调用时间 |

### 7.8 文档管理与资源关系

第一阶段需要把文档纳入统一资源目录。完整 RAG 可暂缓，但文档解析文本、摘要和资源关联需要先建模，否则后续无法让 Agent 引用数据说明。

#### app.document_contents

| 字段 | 类型 | 说明 |
|---|---|---|
| resource_id | uuid PK/FK | 文档资源 ID |
| title | text | 文档标题 |
| extracted_text | text | 解析出的全文文本 |
| summary | text | 摘要 |
| language | text | 语言 |
| page_count | integer | 页数 |
| parse_status | text | pending/running/success/failed |
| parsed_at | timestamptz | 解析时间 |

#### app.document_chunks

第一阶段可以只建表，不强制马上做向量检索。

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 分块 ID |
| document_resource_id | uuid FK | 文档资源 ID |
| chunk_index | integer | 分块序号 |
| content | text | 分块文本 |
| token_count | integer | 估算 token 数 |
| metadata | jsonb | 页码、标题等扩展信息 |

#### app.resource_relations

用于表达文档、数据集、服务、样式、Agent 工具之间的关系。

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 关系 ID |
| source_resource_id | uuid FK | 来源资源 |
| target_resource_id | uuid FK | 目标资源 |
| relation_type | text | describes/publishes/derived_from/uses/related_to |
| confidence | numeric | 关系置信度 |
| note | text | 说明 |
| created_by | uuid | 创建人 |
| created_at | timestamptz | 创建时间 |

### 7.9 任务与审计

#### ops.tasks

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 任务 ID |
| task_type | text | 任务类型 |
| resource_id | uuid | 关联资源 |
| status | text | pending/running/success/failed/canceled |
| progress | numeric | 进度 |
| message | text | 当前消息 |
| payload | jsonb | 输入参数 |
| result | jsonb | 结果 |
| error_message | text | 错误 |
| created_by | uuid | 创建人 |
| created_at | timestamptz | 创建时间 |
| started_at | timestamptz | 开始时间 |
| finished_at | timestamptz | 完成时间 |

约束：

- `progress` 范围为 0 到 100。
- 长任务必须写 `task_type` 和 `resource_id`，便于资源详情页展示处理进度。

#### ops.audit_logs

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid PK | 日志 ID |
| user_id | uuid | 用户 ID |
| action | text | 动作 |
| target_type | text | 目标类型 |
| target_id | uuid | 目标 ID |
| summary | text | 摘要 |
| detail | jsonb | 详情 |
| ip_address | text | IP |
| created_at | timestamptz | 时间 |

### 7.10 建表实施建议

为了第一阶段开发稳定，建表时建议采用以下落地规则：

- 所有主键统一使用 `uuid DEFAULT gen_random_uuid()`。
- 所有状态字段先使用 `text + CHECK`，比 PostgreSQL enum 更方便迭代。
- 所有外键明确 `ON DELETE` 策略，资源主表删除时，子表建议级联删除；审计日志不级联删除。
- 所有核心表增加 `created_at`，需要编辑的表增加 `updated_at`。
- 资源、字段、服务、任务、审计这些高频查询表必须补索引。
- 入库的真实业务空间表放在 `gis` schema，不和平台管理表混在一起。

## 8. 主要用户用例

### UC-01 上传空间数据并入库

参与者：数据管理员  
前置条件：用户有 data.upload 和 data.ingest 权限  
后置结果：数据进入资源目录，并写入 PostGIS

流程：

1. 用户进入数据资源目录。
2. 点击上传数据。
3. 选择 Shapefile ZIP。
4. 系统解析文件并执行质量检查。
5. 用户查看字段、坐标系、空间范围。
6. 用户填写元数据。
7. 用户确认字段标注。
8. 用户点击入库到 PostGIS。
9. 系统创建任务并写入目标表。
10. 系统创建空间索引。
11. 资源状态变为已入库。

异常：

- 缺少 `.shp` 或 `.dbf`：阻断。
- 缺少 `.prj`：警告或阻断，由配置决定。
- 几何非法：阻断或自动修复后警告。

### UC-02 发布数据到 GeoServer 和 Martin

参与者：数据管理员  
前置条件：数据已入库，元数据和字段标注满足发布要求  
后置结果：生成 WMS/WFS/MVT 服务

流程：

1. 用户进入数据详情页。
2. 点击服务发布。
3. 选择发布 GeoServer WMS/WFS。
4. 系统调用 GeoServer REST API 创建 workspace/datastore/layer。
5. 系统登记服务地址。
6. 用户选择发布 Martin MVT。
7. 系统生成 MVT source 配置或刷新 Martin。
8. 用户在地图预览中验证图层。
9. 资源状态变为已发布。

异常：

- GeoServer 连接失败：发布失败，保留错误日志。
- 图层名冲突：提示用户重命名。
- Martin 没有可发布字段：提示检查字段标注。

### UC-03 标注字段并开放给 Agent

参与者：数据审核员  
前置条件：数据已入库或已发布  
后置结果：Agent 可以安全调用该数据

流程：

1. 审核员进入数据标注中心。
2. 查看标注完整度。
3. 补充字段中文名、业务含义、单位。
4. 标记敏感字段。
5. 勾选允许查询、筛选、统计的字段。
6. 选择允许的 Agent 工具。
7. 开启 Agent 可用。
8. 系统写入审计日志。

### UC-04 Agent 浏览和统计数据

参与者：Agent 用户  
前置条件：用户有 agent.use 权限，数据 agent_enabled=true  
后置结果：返回地图图层、统计表和说明

示例问题：

```text
帮我查看城市道路网络数据，并统计不同道路等级的长度。
```

流程：

1. 用户在 Agent 面板输入问题。
2. 系统解析意图。
3. 系统搜索可用数据集。
4. 系统检查权限和字段可用性。
5. 系统构建地图图层。
6. 系统执行分组统计。
7. 系统返回图层、图表、表格和解释。
8. 系统记录 Agent 调用日志。

### UC-05 上传文档并关联数据集

参与者：数据管理员  
前置条件：用户有 data.upload 权限  
后置结果：文档进入资源目录，并可关联数据集

流程：

1. 用户上传 PDF 或 Word。
2. 系统抽取文本。
3. 用户填写文档标题、来源、关键词。
4. 用户选择关联数据集。
5. 系统保存文档资源。
6. 后续 Agent 可在回答中引用文档说明。

第一阶段不强制做完整向量检索，但要预留文本抽取和关联表。

## 9. 建议 API 分组

| API 分组 | 说明 |
|---|---|
| /api/auth | 登录、当前用户 |
| /api/users | 用户和角色 |
| /api/resources | 数据资源目录 |
| /api/uploads | 文件上传 |
| /api/quality | 质量检查结果 |
| /api/metadata | 元数据和字段标注 |
| /api/ingest | 入库任务 |
| /api/services | GeoServer/Martin 发布 |
| /api/tasks | 任务中心 |
| /api/agent | Agent 工具和问答 |
| /api/audit | 审计日志 |

## 10. MVP 开发优先级

### Sprint 1：基础框架与资源目录

- 用户登录骨架。
- 角色权限基础表。
- 资源目录表。
- 文件上传表。
- 数据资源列表页。
- 数据详情页骨架。

### Sprint 2：上传、预检和标注

- 文件上传。
- 空间文件解析。
- 字段识别。
- 质量检查。
- 元数据标注。
- 字段标注。

### Sprint 3：PostGIS 入库

- 入库配置。
- 入库任务。
- PostGIS 表创建。
- 空间索引。
- 入库日志。

### Sprint 4：服务发布

- GeoServer REST 发布。
- Martin 发布或刷新。
- 服务地址登记。
- 地图预览。
- 发布状态管理。

### Sprint 5：Agent 基础调用

- 数据搜索工具。
- 元数据查询工具。
- 字段字典工具。
- 图层构建工具。
- 基础统计工具。
- Agent 调用日志。

## 11. 第一阶段风险点

| 风险 | 说明 | 建议 |
|---|---|---|
| 数据格式复杂 | Shapefile 编码、坐标系、几何非法常见 | 先支持少量格式，质量检查做扎实 |
| GeoServer 发布失败 | REST 参数、workspace、store 易出错 | 封装发布服务，记录完整日志 |
| Agent 误用数据 | 字段未标注会导致误解 | 未完成标注不得开放 Agent |
| 权限过度复杂 | 早期容易拖慢开发 | 先做角色级权限，不做行级权限 |
| 样式不足 | 发布后地图不可读 | 第一阶段先做默认简单样式 |
| 大文件任务超时 | 入库和栅格处理耗时长 | 所有长任务进入任务队列 |

## 12. 下一步实施建议

第一阶段建议先从数据库迁移和后端模型开始，不要先堆 UI。

推荐顺序：

1. 建立 schema 和核心表。
2. 实现资源目录 API。
3. 实现文件上传和资源登记。
4. 实现空间文件解析与质量检查。
5. 实现元数据和字段标注。
6. 实现 PostGIS 入库任务。
7. 实现 GeoServer / Martin 发布。
8. 最后接 Agent 工具。

这样每一步都有可验证结果，系统不会变成只有页面、没有数据闭环的空壳。
