CREATE SCHEMA IF NOT EXISTS app;
CREATE SCHEMA IF NOT EXISTS gis;
CREATE SCHEMA IF NOT EXISTS ops;

CREATE OR REPLACE FUNCTION app.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$;

CREATE TABLE IF NOT EXISTS app.users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  username text NOT NULL UNIQUE,
  display_name text NOT NULL,
  email text UNIQUE,
  password_hash text,
  status text NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT users_status_chk CHECK (status IN ('active', 'disabled'))
);

CREATE TRIGGER trg_users_updated_at
BEFORE UPDATE ON app.users
FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE TABLE IF NOT EXISTS app.roles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  description text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.permissions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  module text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.user_roles (
  user_id uuid NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
  role_id uuid NOT NULL REFERENCES app.roles(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, role_id)
);

CREATE TABLE IF NOT EXISTS app.role_permissions (
  role_id uuid NOT NULL REFERENCES app.roles(id) ON DELETE CASCADE,
  permission_id uuid NOT NULL REFERENCES app.permissions(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (role_id, permission_id)
);

CREATE TABLE IF NOT EXISTS app.data_resources (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  resource_code text NOT NULL UNIQUE,
  name text NOT NULL,
  resource_type text NOT NULL,
  summary text,
  business_category text,
  keywords text[] NOT NULL DEFAULT '{}',
  owner_id uuid REFERENCES app.users(id) ON DELETE SET NULL,
  source_org text,
  permission_level text NOT NULL DEFAULT 'internal',
  lifecycle_status text NOT NULL DEFAULT 'draft',
  quality_status text NOT NULL DEFAULT 'unchecked',
  publish_status text NOT NULL DEFAULT 'unpublished',
  agent_enabled boolean NOT NULL DEFAULT false,
  created_by uuid REFERENCES app.users(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT data_resources_type_chk CHECK (resource_type IN ('vector', 'raster', 'table', 'document', 'service', 'map', 'analysis_result')),
  CONSTRAINT data_resources_permission_chk CHECK (permission_level IN ('public', 'internal', 'sensitive', 'private')),
  CONSTRAINT data_resources_lifecycle_chk CHECK (lifecycle_status IN ('draft', 'uploaded', 'checked', 'annotated', 'ingested', 'published', 'agent_enabled', 'check_failed', 'ingest_failed', 'publish_failed', 'offline', 'archived')),
  CONSTRAINT data_resources_quality_chk CHECK (quality_status IN ('unchecked', 'pass', 'warn', 'block')),
  CONSTRAINT data_resources_publish_chk CHECK (publish_status IN ('unpublished', 'publishing', 'published', 'failed', 'offline')),
  CONSTRAINT data_resources_agent_state_chk CHECK (agent_enabled = false OR lifecycle_status IN ('published', 'agent_enabled'))
);

CREATE TRIGGER trg_data_resources_updated_at
BEFORE UPDATE ON app.data_resources
FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE INDEX IF NOT EXISTS idx_data_resources_type ON app.data_resources(resource_type);
CREATE INDEX IF NOT EXISTS idx_data_resources_lifecycle ON app.data_resources(lifecycle_status);
CREATE INDEX IF NOT EXISTS idx_data_resources_publish ON app.data_resources(publish_status);
CREATE INDEX IF NOT EXISTS idx_data_resources_agent ON app.data_resources(agent_enabled);
CREATE INDEX IF NOT EXISTS idx_data_resources_keywords ON app.data_resources USING gin(keywords);
CREATE INDEX IF NOT EXISTS idx_data_resources_owner ON app.data_resources(owner_id);

CREATE TABLE IF NOT EXISTS app.dataset_metadata (
  resource_id uuid PRIMARY KEY REFERENCES app.data_resources(id) ON DELETE CASCADE,
  dataset_type text NOT NULL,
  geometry_type text,
  srid integer,
  bbox geometry(Polygon, 4326),
  time_start timestamptz,
  time_end timestamptz,
  update_frequency text,
  table_schema text,
  table_name text,
  geom_column text,
  row_count bigint NOT NULL DEFAULT 0,
  file_count integer NOT NULL DEFAULT 0,
  storage_uri text,
  metadata_completeness numeric(5,2) NOT NULL DEFAULT 0,
  extra_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT dataset_metadata_type_chk CHECK (dataset_type IN ('vector', 'raster', 'table', 'document')),
  CONSTRAINT dataset_metadata_completeness_chk CHECK (metadata_completeness >= 0 AND metadata_completeness <= 100),
  CONSTRAINT dataset_metadata_row_count_chk CHECK (row_count >= 0),
  CONSTRAINT dataset_metadata_file_count_chk CHECK (file_count >= 0)
);

CREATE TRIGGER trg_dataset_metadata_updated_at
BEFORE UPDATE ON app.dataset_metadata
FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE INDEX IF NOT EXISTS idx_dataset_metadata_bbox ON app.dataset_metadata USING gist(bbox);
CREATE INDEX IF NOT EXISTS idx_dataset_metadata_table ON app.dataset_metadata(table_schema, table_name);
CREATE INDEX IF NOT EXISTS idx_dataset_metadata_srid ON app.dataset_metadata(srid);

CREATE TABLE IF NOT EXISTS app.resource_files (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  original_name text NOT NULL,
  storage_uri text NOT NULL,
  file_type text NOT NULL,
  mime_type text,
  size_bytes bigint NOT NULL DEFAULT 0,
  checksum text,
  is_primary boolean NOT NULL DEFAULT false,
  parse_status text NOT NULL DEFAULT 'pending',
  parse_result jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT resource_files_size_chk CHECK (size_bytes >= 0),
  CONSTRAINT resource_files_parse_status_chk CHECK (parse_status IN ('pending', 'running', 'success', 'failed'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_resource_files_primary
ON app.resource_files(resource_id)
WHERE is_primary;

CREATE INDEX IF NOT EXISTS idx_resource_files_resource ON app.resource_files(resource_id);
CREATE INDEX IF NOT EXISTS idx_resource_files_checksum ON app.resource_files(checksum);

CREATE TABLE IF NOT EXISTS app.dataset_fields (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  field_name text NOT NULL,
  alias_name text,
  data_type text NOT NULL,
  business_meaning text,
  unit text,
  sample_values jsonb NOT NULL DEFAULT '[]'::jsonb,
  enum_group text,
  is_geometry boolean NOT NULL DEFAULT false,
  is_time boolean NOT NULL DEFAULT false,
  is_display boolean NOT NULL DEFAULT true,
  is_queryable boolean NOT NULL DEFAULT true,
  is_filterable boolean NOT NULL DEFAULT true,
  is_statistical boolean NOT NULL DEFAULT false,
  is_groupable boolean NOT NULL DEFAULT false,
  is_sortable boolean NOT NULL DEFAULT false,
  allow_agent boolean NOT NULL DEFAULT false,
  sensitivity_level text NOT NULL DEFAULT 'internal',
  sort_order integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT dataset_fields_unique_name UNIQUE (resource_id, field_name),
  CONSTRAINT dataset_fields_sensitivity_chk CHECK (sensitivity_level IN ('public', 'internal', 'sensitive', 'blocked')),
  CONSTRAINT dataset_fields_agent_sensitivity_chk CHECK (allow_agent = false OR sensitivity_level IN ('public', 'internal'))
);

CREATE TRIGGER trg_dataset_fields_updated_at
BEFORE UPDATE ON app.dataset_fields
FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE INDEX IF NOT EXISTS idx_dataset_fields_resource ON app.dataset_fields(resource_id);
CREATE INDEX IF NOT EXISTS idx_dataset_fields_agent ON app.dataset_fields(resource_id, allow_agent);
CREATE INDEX IF NOT EXISTS idx_dataset_fields_sensitivity ON app.dataset_fields(sensitivity_level);

CREATE TABLE IF NOT EXISTS app.enum_values (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  enum_group text NOT NULL,
  value_code text NOT NULL,
  value_name text NOT NULL,
  description text,
  sort_order integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT enum_values_unique_code UNIQUE (enum_group, value_code)
);

CREATE INDEX IF NOT EXISTS idx_enum_values_group ON app.enum_values(enum_group);

CREATE TABLE IF NOT EXISTS ops.tasks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  task_type text NOT NULL,
  resource_id uuid REFERENCES app.data_resources(id) ON DELETE SET NULL,
  status text NOT NULL DEFAULT 'pending',
  progress numeric(5,2) NOT NULL DEFAULT 0,
  message text,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  result jsonb NOT NULL DEFAULT '{}'::jsonb,
  error_message text,
  created_by uuid REFERENCES app.users(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz,
  finished_at timestamptz,
  CONSTRAINT tasks_status_chk CHECK (status IN ('pending', 'running', 'success', 'failed', 'canceled')),
  CONSTRAINT tasks_progress_chk CHECK (progress >= 0 AND progress <= 100)
);

CREATE INDEX IF NOT EXISTS idx_tasks_resource ON ops.tasks(resource_id);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON ops.tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_type ON ops.tasks(task_type);
CREATE INDEX IF NOT EXISTS idx_tasks_created_at ON ops.tasks(created_at DESC);

CREATE TABLE IF NOT EXISTS app.quality_checks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  task_id uuid REFERENCES ops.tasks(id) ON DELETE SET NULL,
  overall_status text NOT NULL,
  score numeric(5,2) NOT NULL DEFAULT 0,
  checked_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT quality_checks_status_chk CHECK (overall_status IN ('pass', 'warn', 'block')),
  CONSTRAINT quality_checks_score_chk CHECK (score >= 0 AND score <= 100)
);

CREATE INDEX IF NOT EXISTS idx_quality_checks_resource ON app.quality_checks(resource_id);
CREATE INDEX IF NOT EXISTS idx_quality_checks_status ON app.quality_checks(overall_status);

CREATE TABLE IF NOT EXISTS app.quality_check_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  check_id uuid NOT NULL REFERENCES app.quality_checks(id) ON DELETE CASCADE,
  severity text NOT NULL,
  item_code text NOT NULL,
  message text NOT NULL,
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  fixed boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT quality_check_items_severity_chk CHECK (severity IN ('block', 'warn', 'suggest'))
);

CREATE INDEX IF NOT EXISTS idx_quality_check_items_check ON app.quality_check_items(check_id);
CREATE INDEX IF NOT EXISTS idx_quality_check_items_severity ON app.quality_check_items(severity);

CREATE TABLE IF NOT EXISTS app.ingest_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  task_id uuid REFERENCES ops.tasks(id) ON DELETE SET NULL,
  target_schema text NOT NULL DEFAULT 'gis',
  target_table text NOT NULL,
  write_mode text NOT NULL DEFAULT 'create',
  geom_column text,
  srid integer,
  row_count bigint NOT NULL DEFAULT 0,
  success_count bigint NOT NULL DEFAULT 0,
  failed_count bigint NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT 'pending',
  import_options jsonb NOT NULL DEFAULT '{}'::jsonb,
  field_mapping jsonb NOT NULL DEFAULT '{}'::jsonb,
  started_at timestamptz,
  finished_at timestamptz,
  error_message text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ingest_jobs_write_mode_chk CHECK (write_mode IN ('create', 'overwrite', 'append')),
  CONSTRAINT ingest_jobs_status_chk CHECK (status IN ('pending', 'running', 'success', 'failed')),
  CONSTRAINT ingest_jobs_counts_chk CHECK (row_count >= 0 AND success_count >= 0 AND failed_count >= 0)
);

CREATE INDEX IF NOT EXISTS idx_ingest_jobs_resource ON app.ingest_jobs(resource_id);
CREATE INDEX IF NOT EXISTS idx_ingest_jobs_status ON app.ingest_jobs(status);
CREATE INDEX IF NOT EXISTS idx_ingest_jobs_target ON app.ingest_jobs(target_schema, target_table);

CREATE TABLE IF NOT EXISTS app.service_endpoints (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  service_type text NOT NULL,
  service_name text NOT NULL,
  workspace text,
  datastore text,
  layer_name text NOT NULL,
  endpoint_url text NOT NULL,
  internal_url text,
  capabilities_url text,
  config jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'publishing',
  published_by uuid REFERENCES app.users(id) ON DELETE SET NULL,
  published_at timestamptz,
  error_message text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT service_endpoints_type_chk CHECK (service_type IN ('geoserver_wms', 'geoserver_wfs', 'geoserver_wmts', 'geoserver_wcs', 'martin_mvt')),
  CONSTRAINT service_endpoints_status_chk CHECK (status IN ('publishing', 'published', 'failed', 'offline'))
);

CREATE TRIGGER trg_service_endpoints_updated_at
BEFORE UPDATE ON app.service_endpoints
FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE INDEX IF NOT EXISTS idx_service_endpoints_resource ON app.service_endpoints(resource_id);
CREATE INDEX IF NOT EXISTS idx_service_endpoints_type ON app.service_endpoints(service_type);
CREATE INDEX IF NOT EXISTS idx_service_endpoints_status ON app.service_endpoints(status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_service_endpoints_resource_type_layer
ON app.service_endpoints(resource_id, service_type, layer_name);

CREATE TABLE IF NOT EXISTS app.layer_styles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  name text NOT NULL,
  style_type text NOT NULL,
  config jsonb NOT NULL DEFAULT '{}'::jsonb,
  sld_body text,
  is_default boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT layer_styles_type_chk CHECK (style_type IN ('simple', 'category', 'choropleth', 'raster'))
);

CREATE TRIGGER trg_layer_styles_updated_at
BEFORE UPDATE ON app.layer_styles
FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE INDEX IF NOT EXISTS idx_layer_styles_resource ON app.layer_styles(resource_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_layer_styles_default
ON app.layer_styles(resource_id)
WHERE is_default;

CREATE TABLE IF NOT EXISTS app.agent_tools (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  description text,
  input_schema jsonb NOT NULL DEFAULT '{}'::jsonb,
  output_schema jsonb NOT NULL DEFAULT '{}'::jsonb,
  enabled boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_agent_tools_updated_at
BEFORE UPDATE ON app.agent_tools
FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE TABLE IF NOT EXISTS app.dataset_agent_tools (
  resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  tool_id uuid NOT NULL REFERENCES app.agent_tools(id) ON DELETE CASCADE,
  enabled boolean NOT NULL DEFAULT true,
  config jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (resource_id, tool_id)
);

CREATE INDEX IF NOT EXISTS idx_dataset_agent_tools_enabled ON app.dataset_agent_tools(enabled);

CREATE TABLE IF NOT EXISTS app.agent_call_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid REFERENCES app.users(id) ON DELETE SET NULL,
  resource_id uuid REFERENCES app.data_resources(id) ON DELETE SET NULL,
  tool_code text NOT NULL,
  input jsonb NOT NULL DEFAULT '{}'::jsonb,
  output_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL,
  duration_ms integer,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT agent_call_logs_status_chk CHECK (status IN ('success', 'failed')),
  CONSTRAINT agent_call_logs_duration_chk CHECK (duration_ms IS NULL OR duration_ms >= 0)
);

CREATE INDEX IF NOT EXISTS idx_agent_call_logs_user ON app.agent_call_logs(user_id);
CREATE INDEX IF NOT EXISTS idx_agent_call_logs_resource ON app.agent_call_logs(resource_id);
CREATE INDEX IF NOT EXISTS idx_agent_call_logs_tool ON app.agent_call_logs(tool_code);
CREATE INDEX IF NOT EXISTS idx_agent_call_logs_created ON app.agent_call_logs(created_at DESC);

CREATE TABLE IF NOT EXISTS app.document_contents (
  resource_id uuid PRIMARY KEY REFERENCES app.data_resources(id) ON DELETE CASCADE,
  title text NOT NULL,
  extracted_text text,
  summary text,
  language text,
  page_count integer,
  parse_status text NOT NULL DEFAULT 'pending',
  parsed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT document_contents_page_count_chk CHECK (page_count IS NULL OR page_count >= 0),
  CONSTRAINT document_contents_parse_status_chk CHECK (parse_status IN ('pending', 'running', 'success', 'failed'))
);

CREATE TRIGGER trg_document_contents_updated_at
BEFORE UPDATE ON app.document_contents
FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE TABLE IF NOT EXISTS app.document_chunks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  chunk_index integer NOT NULL,
  content text NOT NULL,
  token_count integer,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT document_chunks_unique_idx UNIQUE (document_resource_id, chunk_index),
  CONSTRAINT document_chunks_index_chk CHECK (chunk_index >= 0),
  CONSTRAINT document_chunks_token_count_chk CHECK (token_count IS NULL OR token_count >= 0)
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_document ON app.document_chunks(document_resource_id);

CREATE TABLE IF NOT EXISTS app.resource_relations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  target_resource_id uuid NOT NULL REFERENCES app.data_resources(id) ON DELETE CASCADE,
  relation_type text NOT NULL,
  confidence numeric(5,2) NOT NULL DEFAULT 100,
  note text,
  created_by uuid REFERENCES app.users(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT resource_relations_type_chk CHECK (relation_type IN ('describes', 'publishes', 'derived_from', 'uses', 'related_to')),
  CONSTRAINT resource_relations_confidence_chk CHECK (confidence >= 0 AND confidence <= 100),
  CONSTRAINT resource_relations_no_self_chk CHECK (source_resource_id <> target_resource_id)
);

CREATE INDEX IF NOT EXISTS idx_resource_relations_source ON app.resource_relations(source_resource_id);
CREATE INDEX IF NOT EXISTS idx_resource_relations_target ON app.resource_relations(target_resource_id);
CREATE INDEX IF NOT EXISTS idx_resource_relations_type ON app.resource_relations(relation_type);

CREATE TABLE IF NOT EXISTS ops.audit_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid REFERENCES app.users(id) ON DELETE SET NULL,
  action text NOT NULL,
  target_type text NOT NULL,
  target_id uuid,
  summary text,
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  ip_address text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_user ON ops.audit_logs(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON ops.audit_logs(action);
CREATE INDEX IF NOT EXISTS idx_audit_logs_target ON ops.audit_logs(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON ops.audit_logs(created_at DESC);

INSERT INTO app.roles (code, name, description)
VALUES
  ('platform_admin', '平台管理员', '管理系统配置、用户权限、服务连接和全部资源'),
  ('data_admin', '数据管理员', '负责数据上传、标注、入库、发布和下线'),
  ('data_reviewer', '数据审核员', '负责数据标注审核、发布审核和 Agent 开放审核'),
  ('business_analyst', '业务分析用户', '使用已发布数据、地图和统计分析能力'),
  ('agent_user', 'Agent 用户', '通过自然语言浏览、统计和分析授权数据'),
  ('viewer', '只读访客', '查看公开资源和公开服务')
ON CONFLICT (code) DO NOTHING;

INSERT INTO app.permissions (code, name, module)
VALUES
  ('data.upload', '上传数据', 'data'),
  ('data.view', '查看数据资源', 'data'),
  ('data.edit_metadata', '编辑元数据', 'data'),
  ('data.edit_fields', '编辑字段标注', 'data'),
  ('data.ingest', '执行入库', 'data'),
  ('data.delete', '删除数据资源', 'data'),
  ('service.publish', '发布服务', 'service'),
  ('service.offline', '下线服务', 'service'),
  ('agent.enable_dataset', '允许数据被 Agent 使用', 'agent'),
  ('agent.use', '使用 Agent 问答和分析', 'agent'),
  ('task.view', '查看任务', 'task'),
  ('task.retry', '重试任务', 'task'),
  ('audit.view', '查看审计日志', 'audit'),
  ('system.manage_users', '用户角色管理', 'system'),
  ('system.manage_settings', '系统配置管理', 'system')
ON CONFLICT (code) DO NOTHING;

INSERT INTO app.role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM app.roles r
CROSS JOIN app.permissions p
WHERE r.code = 'platform_admin'
ON CONFLICT DO NOTHING;

INSERT INTO app.role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM app.roles r
JOIN app.permissions p ON p.code IN (
  'data.upload', 'data.view', 'data.edit_metadata', 'data.edit_fields',
  'data.ingest', 'service.publish', 'service.offline',
  'task.view', 'task.retry'
)
WHERE r.code = 'data_admin'
ON CONFLICT DO NOTHING;

INSERT INTO app.role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM app.roles r
JOIN app.permissions p ON p.code IN (
  'data.view', 'data.edit_metadata', 'data.edit_fields',
  'service.publish', 'agent.enable_dataset', 'task.view', 'audit.view'
)
WHERE r.code = 'data_reviewer'
ON CONFLICT DO NOTHING;

INSERT INTO app.role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM app.roles r
JOIN app.permissions p ON p.code IN ('data.view', 'agent.use', 'task.view')
WHERE r.code = 'business_analyst'
ON CONFLICT DO NOTHING;

INSERT INTO app.role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM app.roles r
JOIN app.permissions p ON p.code IN ('data.view', 'agent.use')
WHERE r.code = 'agent_user'
ON CONFLICT DO NOTHING;

INSERT INTO app.role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM app.roles r
JOIN app.permissions p ON p.code IN ('data.view')
WHERE r.code = 'viewer'
ON CONFLICT DO NOTHING;

INSERT INTO app.agent_tools (code, name, description, input_schema, output_schema)
VALUES
  ('search_data_catalog', '搜索数据资源', '按关键词、类型、区域和时间搜索可用数据资源', '{}'::jsonb, '{}'::jsonb),
  ('get_dataset_metadata', '查看数据元信息', '读取数据集说明、空间范围、时间范围和发布状态', '{}'::jsonb, '{}'::jsonb),
  ('get_field_dictionary', '查看字段字典', '读取字段中文名、业务含义、单位和可用性', '{}'::jsonb, '{}'::jsonb),
  ('build_map_layer', '构建地图图层', '生成前端可加载的 WMS、WFS 或 MVT 图层配置', '{}'::jsonb, '{}'::jsonb),
  ('query_dataset_count', '查询记录数量', '查询授权数据集记录数量', '{}'::jsonb, '{}'::jsonb),
  ('group_by_field', '按字段分组统计', '基于已授权字段做分组统计', '{}'::jsonb, '{}'::jsonb),
  ('spatial_filter_stats', '空间过滤统计', '按空间范围或行政区过滤后做统计', '{}'::jsonb, '{}'::jsonb)
ON CONFLICT (code) DO NOTHING;
