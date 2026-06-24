# WebGIS 后端 API 当前状态

日期：2026-06-24

## 已完成模块

### 健康与系统状态

- `GET /health`
- `GET /api/health`
- `GET /api/health/db`
- `GET /api/system/status`

### 认证

- `POST /api/auth/bootstrap-admin`
- `POST /api/auth/login`
- `GET /api/auth/me`

`bootstrap-admin` 只在用户表为空时可用，用于创建第一个平台管理员。之后创建用户、分配角色、入库、发布、开放 Agent、查看审计等写操作会走 Bearer Token 权限校验。

当前本地开发库已初始化管理员：

- 用户名：`admin`
- 初始密码：`Admin123456`

后续应在接入前端登录页后立即修改初始密码。

### 数据资源目录

- `GET /api/resources`
- `POST /api/resources`
- `GET /api/resources/{resource_id}`
- `PATCH /api/resources/{resource_id}`
- `POST /api/resources/{resource_id}/files`
- `GET /api/resources/{resource_id}/files`
- `POST /api/resources/{resource_id}/files/{file_id}/parse`
- `PUT /api/resources/{resource_id}/metadata`
- `GET /api/resources/{resource_id}/metadata`
- `POST /api/resources/{resource_id}/fields`
- `GET /api/resources/{resource_id}/fields`
- `PATCH /api/resources/{resource_id}/fields/{field_id}`
- `DELETE /api/resources/{resource_id}/fields/{field_id}`

### 质量检查

- `GET /api/resources/{resource_id}/quality-checks`
- `POST /api/quality-checks`
- `GET /api/quality-checks/{check_id}`
- `POST /api/resources/{resource_id}/quality-checks/run`

当前质量检查为基础规则版：检查是否存在文件、元数据、字段字典，并写入质量检查批次和任务记录。

### 任务中心

- `GET /api/tasks`
- `POST /api/tasks`
- `GET /api/tasks/{task_id}`
- `PATCH /api/tasks/{task_id}`

### PostGIS 入库

- `GET /api/ingest/jobs`
- `POST /api/ingest/jobs`
- `GET /api/ingest/jobs/{job_id}`
- `PATCH /api/ingest/jobs/{job_id}`
- `POST /api/ingest/resources/{resource_id}/run`

当前入库能力会根据字段字典在 `gis` schema 下创建目标表、空间索引，并登记入库任务和入库记录。真实文件内容导入可在 Worker 中继续接 GDAL/ogr2ogr 或 GeoPandas。

### Worker 后台任务

Worker 当前会从 `ops.tasks` 领取 `pending` 任务并执行：

- `parse_file`：轻量文件解析。
- `quality_check`：基础质量检查。
- `ingest`：根据字段字典创建 PostGIS 目标表。

轻量文件解析当前支持：

- CSV：识别字段、示例值和基础字段类型。
- GeoJSON：识别属性字段、几何字段、几何类型和 bbox。
- Shapefile ZIP：检查 `.shp`、`.dbf`、`.shx` 是否齐全。

Worker 已挂载 `/data/uploads`，与 API 上传目录一致。

### 服务发布

- `GET /api/services`
- `POST /api/services`
- `GET /api/services/{service_id}`
- `PATCH /api/services/{service_id}`
- `GET /api/resources/{resource_id}/services`
- `POST /api/resources/{resource_id}/publish`
- `POST /api/resources/{resource_id}/offline`
- `POST /api/styles`
- `GET /api/resources/{resource_id}/styles`

当前发布能力会登记 GeoServer WMS、GeoServer WFS、Martin MVT 的服务地址并维护发布状态。GeoServer REST 的真实 workspace/datastore/layer 创建逻辑后续可在该模块内增强。

### Agent 数据接口

- `GET /api/agent/tools`
- `POST /api/agent/resources/{resource_id}/tools`
- `POST /api/agent/resources/{resource_id}/enable`
- `GET /api/agent/catalog`
- `GET /api/agent/resources/{resource_id}/metadata`
- `GET /api/agent/resources/{resource_id}/fields`
- `GET /api/agent/resources/{resource_id}/layer-config`
- `GET /api/agent/resources/{resource_id}/count`
- `GET /api/agent/resources/{resource_id}/group-by/{field_name}`
- `GET /api/agent/logs`

Agent 接口只访问 `agent_enabled=true` 的资源。字段必须显式 `allow_agent=true`，且敏感级别不能是 `sensitive` 或 `blocked`。

### 用户、角色、权限

- `GET /api/users`
- `POST /api/users`
- `GET /api/users/{user_id}`
- `PATCH /api/users/{user_id}`
- `PUT /api/users/{user_id}/roles`
- `GET /api/roles`
- `GET /api/permissions`

当前为管理接口骨架。登录、JWT、请求级权限拦截尚未接入。

### 审计日志

- `GET /api/audit/logs`
- `POST /api/audit/logs`

Agent 调用日志独立记录在 `app.agent_call_logs`，普通操作审计记录在 `ops.audit_logs`。

## 已验证流程

- 创建资源 -> 写元数据 -> 写字段 -> 入库建表。
- 入库后发布 WMS/WFS/MVT 服务记录。
- 开启 Agent 工具 -> 开放字段 -> 搜索目录 -> 构建图层 -> 计数 -> 分组统计。
- 创建用户 -> 分配角色 -> 查询角色权限 -> 写审计日志。

## 下一步建议

1. 在 Worker 中增强真实文件入库：
   - GeoJSON 写入 PostGIS 记录。
   - Shapefile ZIP 通过 GDAL/ogr2ogr 入库。
   - GeoPackage、CSV/Excel、PDF/Word 文档解析。
2. 在服务发布模块中接入 GeoServer REST API：
   - 创建 workspace。
   - 创建 PostGIS datastore。
   - 发布 feature type。
   - 设置 bbox 和默认样式。
3. 扩展请求级权限检查：
   - 当前已保护关键写操作。
   - 后续可按页面联调情况逐步保护读接口。
4. 前端联调时优先使用 `/api/system/status` 和 `/api/health/db` 判断后端状态。

## Docker 恢复后验证命令

Docker Desktop 启动后，在 `D:\dev\webgis` 执行：

```powershell
docker compose --env-file .env -f compose.yaml up -d --build api worker
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/system/status | ConvertTo-Json -Depth 10
Invoke-RestMethod -Uri http://127.0.0.1:8000/openapi.json | Select-Object -ExpandProperty paths
powershell -ExecutionPolicy Bypass -File D:\dev\webgis\scripts\smoke-worker-parse.ps1
```
