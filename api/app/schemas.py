from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


ResourceType = Literal[
    "vector",
    "raster",
    "table",
    "document",
    "service",
    "map",
    "analysis_result",
]
PermissionLevel = Literal["public", "internal", "sensitive", "private"]
LifecycleStatus = Literal[
    "draft",
    "uploaded",
    "checked",
    "annotated",
    "ingested",
    "published",
    "agent_enabled",
    "check_failed",
    "ingest_failed",
    "publish_failed",
    "offline",
    "archived",
]
QualityStatus = Literal["unchecked", "pass", "warn", "block"]
PublishStatus = Literal["unpublished", "publishing", "published", "failed", "offline"]
DatasetType = Literal["vector", "raster", "table", "document"]
SensitivityLevel = Literal["public", "internal", "sensitive", "blocked"]
TaskStatus = Literal["pending", "running", "success", "failed", "canceled"]
QualityOverallStatus = Literal["pass", "warn", "block"]
QualitySeverity = Literal["block", "warn", "suggest"]
IngestWriteMode = Literal["create", "overwrite", "append"]
IngestStatus = Literal["pending", "running", "success", "failed"]
ServiceType = Literal["geoserver_wms", "geoserver_wfs", "geoserver_wmts", "geoserver_wcs", "martin_mvt"]
ServiceStatus = Literal["publishing", "published", "failed", "offline"]
LayerStyleType = Literal["simple", "category", "choropleth", "raster"]
AgentCallStatus = Literal["success", "failed"]
DocumentParseStatus = Literal["pending", "running", "success", "failed"]
RelationType = Literal["describes", "publishes", "derived_from", "uses", "related_to"]


class ResourceBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    resource_type: ResourceType
    summary: str | None = None
    business_category: str | None = None
    keywords: list[str] = Field(default_factory=list)
    source_org: str | None = None
    permission_level: PermissionLevel = "internal"


class ResourceCreate(ResourceBase):
    resource_code: str | None = Field(default=None, max_length=80)
    lifecycle_status: LifecycleStatus = "draft"


class ResourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = None
    business_category: str | None = None
    keywords: list[str] | None = None
    source_org: str | None = None
    permission_level: PermissionLevel | None = None
    lifecycle_status: LifecycleStatus | None = None
    quality_status: QualityStatus | None = None
    publish_status: PublishStatus | None = None
    agent_enabled: bool | None = None


class ResourceRead(ResourceBase):
    id: UUID
    resource_code: str
    lifecycle_status: LifecycleStatus
    quality_status: QualityStatus
    publish_status: PublishStatus
    agent_enabled: bool
    created_at: datetime
    updated_at: datetime


class ResourceListResponse(BaseModel):
    items: list[ResourceRead]
    total: int
    limit: int
    offset: int


class ResourceFileRead(BaseModel):
    id: UUID
    resource_id: UUID
    original_name: str
    storage_uri: str
    file_type: str
    mime_type: str | None
    size_bytes: int
    checksum: str | None
    is_primary: bool
    parse_status: str
    parse_result: dict[str, Any]
    created_at: datetime


class DatasetMetadataUpsert(BaseModel):
    dataset_type: DatasetType
    geometry_type: str | None = None
    srid: int | None = None
    bbox: list[float] | None = Field(
        default=None,
        description="WGS84 bbox in [minx, miny, maxx, maxy].",
        min_length=4,
        max_length=4,
    )
    time_start: datetime | None = None
    time_end: datetime | None = None
    update_frequency: str | None = None
    table_schema: str | None = None
    table_name: str | None = None
    geom_column: str | None = None
    row_count: int = 0
    file_count: int = 0
    storage_uri: str | None = None
    metadata_completeness: float = 0
    extra_metadata: dict[str, Any] = Field(default_factory=dict)


class DatasetMetadataRead(DatasetMetadataUpsert):
    resource_id: UUID
    bbox_geojson: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class DatasetFieldBase(BaseModel):
    field_name: str = Field(min_length=1, max_length=128)
    alias_name: str | None = None
    data_type: str = Field(min_length=1, max_length=80)
    business_meaning: str | None = None
    unit: str | None = None
    sample_values: list[Any] = Field(default_factory=list)
    enum_group: str | None = None
    is_geometry: bool = False
    is_time: bool = False
    is_display: bool = True
    is_queryable: bool = True
    is_filterable: bool = True
    is_statistical: bool = False
    is_groupable: bool = False
    is_sortable: bool = False
    allow_agent: bool = False
    sensitivity_level: SensitivityLevel = "internal"
    sort_order: int = 0


class DatasetFieldCreate(DatasetFieldBase):
    pass


class DatasetFieldUpdate(BaseModel):
    alias_name: str | None = None
    data_type: str | None = None
    business_meaning: str | None = None
    unit: str | None = None
    sample_values: list[Any] | None = None
    enum_group: str | None = None
    is_geometry: bool | None = None
    is_time: bool | None = None
    is_display: bool | None = None
    is_queryable: bool | None = None
    is_filterable: bool | None = None
    is_statistical: bool | None = None
    is_groupable: bool | None = None
    is_sortable: bool | None = None
    allow_agent: bool | None = None
    sensitivity_level: SensitivityLevel | None = None
    sort_order: int | None = None


class DatasetFieldRead(DatasetFieldBase):
    id: UUID
    resource_id: UUID
    created_at: datetime
    updated_at: datetime


class TaskCreate(BaseModel):
    task_type: str = Field(min_length=1, max_length=80)
    resource_id: UUID | None = None
    status: TaskStatus = "pending"
    progress: float = Field(default=0, ge=0, le=100)
    message: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class TaskUpdate(BaseModel):
    status: TaskStatus | None = None
    progress: float | None = Field(default=None, ge=0, le=100)
    message: str | None = None
    result: dict[str, Any] | None = None
    error_message: str | None = None


class TaskRead(BaseModel):
    id: UUID
    task_type: str
    resource_id: UUID | None
    status: TaskStatus
    progress: float
    message: str | None
    payload: dict[str, Any]
    result: dict[str, Any]
    error_message: str | None
    created_by: UUID | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class TaskListResponse(BaseModel):
    items: list[TaskRead]
    total: int
    limit: int
    offset: int


class QualityCheckItemCreate(BaseModel):
    severity: QualitySeverity
    item_code: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1)
    detail: dict[str, Any] = Field(default_factory=dict)
    fixed: bool = False


class QualityCheckCreate(BaseModel):
    resource_id: UUID
    task_id: UUID | None = None
    overall_status: QualityOverallStatus
    score: float = Field(default=0, ge=0, le=100)
    items: list[QualityCheckItemCreate] = Field(default_factory=list)


class QualityCheckItemRead(QualityCheckItemCreate):
    id: UUID
    check_id: UUID
    created_at: datetime


class QualityCheckRead(BaseModel):
    id: UUID
    resource_id: UUID
    task_id: UUID | None
    overall_status: QualityOverallStatus
    score: float
    checked_at: datetime
    items: list[QualityCheckItemRead] = Field(default_factory=list)


class QualityCheckListResponse(BaseModel):
    items: list[QualityCheckRead]
    total: int
    limit: int
    offset: int


class QualityRunResponse(BaseModel):
    task: TaskRead
    check: QualityCheckRead


class IngestJobCreate(BaseModel):
    resource_id: UUID
    target_schema: str = Field(default="gis", min_length=1, max_length=63)
    target_table: str | None = Field(default=None, max_length=63)
    write_mode: IngestWriteMode = "create"
    geom_column: str | None = Field(default=None, max_length=63)
    srid: int | None = None
    import_options: dict[str, Any] = Field(default_factory=dict)
    field_mapping: dict[str, Any] = Field(default_factory=dict)


class IngestJobUpdate(BaseModel):
    status: IngestStatus | None = None
    row_count: int | None = Field(default=None, ge=0)
    success_count: int | None = Field(default=None, ge=0)
    failed_count: int | None = Field(default=None, ge=0)
    error_message: str | None = None


class IngestJobRead(BaseModel):
    id: UUID
    resource_id: UUID
    task_id: UUID | None
    target_schema: str
    target_table: str
    write_mode: IngestWriteMode
    geom_column: str | None
    srid: int | None
    row_count: int
    success_count: int
    failed_count: int
    status: IngestStatus
    import_options: dict[str, Any]
    field_mapping: dict[str, Any]
    started_at: datetime | None
    finished_at: datetime | None
    error_message: str | None
    created_at: datetime


class IngestJobListResponse(BaseModel):
    items: list[IngestJobRead]
    total: int
    limit: int
    offset: int


class IngestRunResponse(BaseModel):
    task: TaskRead
    job: IngestJobRead


class ServiceEndpointCreate(BaseModel):
    resource_id: UUID
    service_type: ServiceType
    service_name: str | None = Field(default=None, max_length=160)
    workspace: str | None = Field(default="webgis", max_length=80)
    datastore: str | None = Field(default="postgis", max_length=80)
    layer_name: str | None = Field(default=None, max_length=160)
    endpoint_url: str | None = None
    internal_url: str | None = None
    capabilities_url: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    status: ServiceStatus = "published"


class ServiceEndpointUpdate(BaseModel):
    service_name: str | None = None
    workspace: str | None = None
    datastore: str | None = None
    layer_name: str | None = None
    endpoint_url: str | None = None
    internal_url: str | None = None
    capabilities_url: str | None = None
    config: dict[str, Any] | None = None
    status: ServiceStatus | None = None
    error_message: str | None = None


class ServiceEndpointRead(BaseModel):
    id: UUID
    resource_id: UUID
    service_type: ServiceType
    service_name: str
    workspace: str | None
    datastore: str | None
    layer_name: str
    endpoint_url: str
    internal_url: str | None
    capabilities_url: str | None
    config: dict[str, Any]
    status: ServiceStatus
    published_by: UUID | None
    published_at: datetime | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class ServiceEndpointListResponse(BaseModel):
    items: list[ServiceEndpointRead]
    total: int
    limit: int
    offset: int


class LayerStyleCreate(BaseModel):
    resource_id: UUID
    name: str = Field(min_length=1, max_length=160)
    style_type: LayerStyleType = "simple"
    config: dict[str, Any] = Field(default_factory=dict)
    sld_body: str | None = None
    is_default: bool = False


class LayerStyleRead(LayerStyleCreate):
    id: UUID
    created_at: datetime
    updated_at: datetime


class AgentToolRead(BaseModel):
    id: UUID
    code: str
    name: str
    description: str | None
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class DatasetAgentToolSet(BaseModel):
    tool_codes: list[str] = Field(default_factory=list)
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class DatasetAgentToolRead(BaseModel):
    resource_id: UUID
    tool_id: UUID
    tool_code: str
    tool_name: str
    enabled: bool
    config: dict[str, Any]
    created_at: datetime


class AgentCatalogResponse(BaseModel):
    items: list[ResourceRead]
    total: int
    limit: int
    offset: int


class AgentLayerConfig(BaseModel):
    resource: ResourceRead
    metadata: DatasetMetadataRead | None = None
    services: list[ServiceEndpointRead] = Field(default_factory=list)


class AgentCountResponse(BaseModel):
    resource_id: UUID
    table_schema: str | None
    table_name: str | None
    count: int


class AgentGroupByResponse(BaseModel):
    resource_id: UUID
    field_name: str
    items: list[dict[str, Any]]


class AgentCallLogRead(BaseModel):
    id: UUID
    user_id: UUID | None
    resource_id: UUID | None
    tool_code: str
    input: dict[str, Any]
    output_summary: dict[str, Any]
    status: AgentCallStatus
    duration_ms: int | None
    created_at: datetime


class AuditLogCreate(BaseModel):
    user_id: UUID | None = None
    action: str = Field(min_length=1, max_length=120)
    target_type: str = Field(min_length=1, max_length=80)
    target_id: UUID | None = None
    summary: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)
    ip_address: str | None = None


class AuditLogRead(AuditLogCreate):
    id: UUID
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogRead]
    total: int
    limit: int
    offset: int


UserStatus = Literal["active", "disabled"]


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=120)
    email: str | None = None
    password: str | None = Field(default=None, min_length=6)
    password_hash: str | None = None
    status: UserStatus = "active"


class UserUpdate(BaseModel):
    display_name: str | None = None
    email: str | None = None
    password: str | None = Field(default=None, min_length=6)
    password_hash: str | None = None
    status: UserStatus | None = None


class RoleRead(BaseModel):
    id: UUID
    code: str
    name: str
    description: str | None
    created_at: datetime


class PermissionRead(BaseModel):
    id: UUID
    code: str
    name: str
    module: str
    created_at: datetime


class UserRead(BaseModel):
    id: UUID
    username: str
    display_name: str
    email: str | None
    status: UserStatus
    created_at: datetime
    updated_at: datetime
    roles: list[RoleRead] = Field(default_factory=list)
    permissions: list[PermissionRead] = Field(default_factory=list)


class UserListResponse(BaseModel):
    items: list[UserRead]
    total: int
    limit: int
    offset: int


class UserRoleSet(BaseModel):
    role_codes: list[str] = Field(default_factory=list)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserRead
