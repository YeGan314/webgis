# WebGIS 后端项目新对话交接记录

日期：2026-06-24

## 项目位置

- 工作目录：`D:\dev\webgis`
- 后端 API：`D:\dev\webgis\api`
- Worker：`D:\dev\webgis\worker`
- 数据库初始化脚本：`D:\dev\webgis\postgres\init`
- 产品设计文档：`D:\dev\webgis\docs\phase-1-product-design.md`
- 后端接口状态文档：`D:\dev\webgis\docs\backend-api-status.md`
- Worker 解析烟测脚本：`D:\dev\webgis\scripts\smoke-worker-parse.ps1`

## 当前环境

- Windows 11 Pro
- WSL2 Ubuntu 24.04
- Docker Desktop
- Docker Compose 项目：`webgis`
- PostgreSQL/PostGIS 容器：`webgis-postgis`
- Redis 容器：`webgis-redis`
- GeoServer 容器：`webgis-geoserver`
- Martin 容器：`webgis-martin`
- FastAPI 容器：`webgis-api`
- Worker 容器：`webgis-worker`
- Nginx 容器：`webgis-nginx`

## 数据库连接

- 数据库：`webgis`
- 用户：`webgis`
- 密码：`webgis_dev_password`
- 宿主机端口：`5432`
- Navicat 连接：`127.0.0.1:5432`

## 本地服务地址

- API：`http://127.0.0.1:8000`
- API 文档：`http://127.0.0.1:8000/docs`
- 系统状态：`http://127.0.0.1:8000/api/system/status`
- GeoServer：`http://127.0.0.1:8080/geoserver`
- Martin：`http://127.0.0.1:3000`

## 管理员账号

当前开发库已初始化管理员：

- 用户名：`admin`
- 密码：`Admin123456`

注意：接入前端登录页后应修改初始密码。

## 已完成后端模块

### 数据资源目录

已实现资源创建、查询、更新、文件上传、文件列表、元数据、字段字典等接口。

主要路由：

- `/api/resources`
- `/api/resources/{resource_id}`
- `/api/resources/{resource_id}/files`
- `/api/resources/{resource_id}/metadata`
- `/api/resources/{resource_id}/fields`

### 质量检查

已实现基础质量检查：

- 检查是否上传文件。
- 检查是否有主文件。
- 检查是否填写元数据。
- 检查是否有字段字典。

主要路由：

- `/api/resources/{resource_id}/quality-checks`
- `/api/resources/{resource_id}/quality-checks/run`
- `/api/quality-checks`

### 任务中心

已实现任务创建、查询、更新。

主要路由：

- `/api/tasks`
- `/api/tasks/{task_id}`

### PostGIS 入库

已实现入库任务和建表骨架：

- 根据字段字典在 `gis` schema 下创建目标表。
- 创建空间索引。
- 更新资源状态和元数据里的目标表信息。

主要路由：

- `/api/ingest/jobs`
- `/api/ingest/resources/{resource_id}/run`

### 服务发布

已实现发布记录登记：

- GeoServer WMS 地址登记。
- GeoServer WFS 地址登记。
- Martin MVT 地址登记。
- 服务下线。
- 图层样式记录。

主要路由：

- `/api/services`
- `/api/resources/{resource_id}/publish`
- `/api/resources/{resource_id}/offline`
- `/api/styles`

当前 GeoServer REST 的真实 workspace/datastore/layer 创建逻辑尚未接入。

### Agent 数据接口

已实现：

- 搜索 Agent 可用数据。
- 获取元数据。
- 获取字段字典。
- 生成地图图层配置。
- 查询记录数量。
- 按字段分组统计。
- Agent 调用日志。

主要路由：

- `/api/agent/tools`
- `/api/agent/catalog`
- `/api/agent/resources/{resource_id}/metadata`
- `/api/agent/resources/{resource_id}/fields`
- `/api/agent/resources/{resource_id}/layer-config`
- `/api/agent/resources/{resource_id}/count`
- `/api/agent/resources/{resource_id}/group-by/{field_name}`
- `/api/agent/logs`

### 用户、角色、权限、认证

已实现：

- 初始化管理员。
- 登录。
- 当前用户。
- 用户管理。
- 角色查询。
- 权限查询。
- 用户分配角色。
- 关键写操作权限保护。

主要路由：

- `/api/auth/bootstrap-admin`
- `/api/auth/login`
- `/api/auth/me`
- `/api/users`
- `/api/roles`
- `/api/permissions`

### 审计日志

已实现审计日志写入和查询。

主要路由：

- `/api/audit/logs`

### Worker 后台任务

Worker 已从空循环升级为任务执行器：

- 从 `ops.tasks` 领取 `pending` 任务。
- 支持 `parse_file`。
- 支持 `quality_check`。
- 支持 `ingest`。

当前轻量解析支持：

- CSV：识别字段、示例值和基础类型。
- GeoJSON：识别属性字段、几何字段、几何类型和 bbox。
- Shapefile ZIP：检查 `.shp`、`.dbf`、`.shx` 是否齐全。

## 已验证

已验证内容：

- API 和 Worker 构建成功。
- `/api/system/status` 正常。
- `admin` 登录成功。
- `admin` 拥有 15 个权限。
- Worker CSV 解析烟测通过。
- CSV 自动生成字段：`name`、`category`、`value`。

验证脚本：

```powershell
cd D:\dev\webgis
docker compose --env-file .env -f compose.yaml up -d --build api worker
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/system/status | ConvertTo-Json -Depth 10
powershell -ExecutionPolicy Bypass -File D:\dev\webgis\scripts\smoke-worker-parse.ps1
```

## 下一步建议

优先级建议：

1. 把 Worker 的 CSV/GeoJSON 从“字段解析”升级为“真实写入 PostGIS 记录”。
2. 接入 Shapefile ZIP 的 GDAL/ogr2ogr 入库。
3. 接入 GeoServer REST API，真正创建 workspace、datastore、feature type。
4. 前端项目连接后端 API，先做登录、资源目录、上传解析、字段标注、发布记录页面。
5. 再做 Agent 面板的数据搜索、图层配置、统计调用。

## 新对话启动建议

新对话可以这样说：

```text
请读取 D:\dev\webgis\docs\handoff-new-chat.md 和 D:\dev\webgis\docs\backend-api-status.md，
继续协助我新建前端/后台管理项目，并连接 D:\dev\webgis\api 的 FastAPI 后端接口。
后端 API 地址是 http://127.0.0.1:8000。
```

如果新对话不能直接读取旧对话历史，读取上述文档即可恢复主要上下文。
