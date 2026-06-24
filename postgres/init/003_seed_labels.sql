INSERT INTO app.roles (code, name, description)
VALUES
  ('platform_admin', '平台管理员', '管理系统配置、用户权限、服务连接和全部资源'),
  ('data_admin', '数据管理员', '负责数据上传、标注、入库、发布和下线'),
  ('data_reviewer', '数据审核员', '负责数据标注审核、发布审核和 Agent 开放审核'),
  ('business_analyst', '业务分析用户', '使用已发布数据、地图和统计分析能力'),
  ('agent_user', 'Agent 用户', '通过自然语言浏览、统计和分析授权数据'),
  ('viewer', '只读访客', '查看公开资源和公开服务')
ON CONFLICT (code) DO UPDATE
SET name = EXCLUDED.name,
    description = EXCLUDED.description;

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
ON CONFLICT (code) DO UPDATE
SET name = EXCLUDED.name,
    module = EXCLUDED.module;

INSERT INTO app.agent_tools (code, name, description, input_schema, output_schema)
VALUES
  ('search_data_catalog', '搜索数据资源', '按关键词、类型、区域和时间搜索可用数据资源', '{}'::jsonb, '{}'::jsonb),
  ('get_dataset_metadata', '查看数据元信息', '读取数据集说明、空间范围、时间范围和发布状态', '{}'::jsonb, '{}'::jsonb),
  ('get_field_dictionary', '查看字段字典', '读取字段中文名、业务含义、单位和可用性', '{}'::jsonb, '{}'::jsonb),
  ('build_map_layer', '构建地图图层', '生成前端可加载的 WMS、WFS 或 MVT 图层配置', '{}'::jsonb, '{}'::jsonb),
  ('query_dataset_count', '查询记录数量', '查询授权数据集记录数量', '{}'::jsonb, '{}'::jsonb),
  ('group_by_field', '按字段分组统计', '基于已授权字段做分组统计', '{}'::jsonb, '{}'::jsonb),
  ('spatial_filter_stats', '空间过滤统计', '按空间范围或行政区过滤后做统计', '{}'::jsonb, '{}'::jsonb)
ON CONFLICT (code) DO UPDATE
SET name = EXCLUDED.name,
    description = EXCLUDED.description,
    input_schema = EXCLUDED.input_schema,
    output_schema = EXCLUDED.output_schema;
