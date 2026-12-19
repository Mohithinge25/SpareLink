"""Add real organization onboarding, verification and inventory trust metadata."""
from alembic import op
import sqlalchemy as sa

revision = "002_organization_trust"
down_revision = "001_initial_schema"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    org_columns = {c["name"] for c in inspector.get_columns("organizations")}
    org_fks = {fk.get("name") for fk in inspector.get_foreign_keys("organizations")}
    with op.batch_alter_table("organizations") as batch:
        for col in [
            sa.Column("industry_category", sa.String(120), nullable=False, server_default="General"),
            sa.Column("gstin", sa.String(15), nullable=True),
            sa.Column("business_registration", sa.Text(), nullable=False, server_default=""),
            sa.Column("verification_status", sa.String(30), nullable=False, server_default="Unverified"),
            sa.Column("verification_notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("verified_by_id", sa.Integer(), nullable=True),
        ]:
            if col.name not in org_columns:
                batch.add_column(col)
        if "verified_by_id" not in org_columns and "fk_organizations_verified_by" not in org_fks:
            batch.create_foreign_key("fk_organizations_verified_by", "organizations", ["verified_by_id"], ["id"])
    org_indexes = {i["name"] for i in sa.inspect(bind).get_indexes("organizations")}
    for name, cols, unique in [
        ("ix_organizations_industry_category", ["industry_category"], False),
        ("ix_organizations_verification_status", ["verification_status"], False),
        ("ix_organizations_gstin", ["gstin"], True),
    ]:
        if name not in org_indexes:
            op.create_index(name, "organizations", cols, unique=unique)

    inv_columns = {c["name"] for c in sa.inspect(bind).get_columns("inventory")}
    inv_fks = {fk.get("name") for fk in sa.inspect(bind).get_foreign_keys("inventory")}
    with op.batch_alter_table("inventory") as batch:
        for col in [
            sa.Column("is_sample", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("report_status", sa.String(24), nullable=False, server_default="Clear"),
            sa.Column("report_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("reported_by_org_id", sa.Integer(), nullable=True),
            sa.Column("reviewed_by_org_id", sa.Integer(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        ]:
            if col.name not in inv_columns:
                batch.add_column(col)
        if "reported_by_org_id" not in inv_columns and "fk_inventory_reported_by" not in inv_fks:
            batch.create_foreign_key("fk_inventory_reported_by", "organizations", ["reported_by_org_id"], ["id"])
        if "reviewed_by_org_id" not in inv_columns and "fk_inventory_reviewed_by" not in inv_fks:
            batch.create_foreign_key("fk_inventory_reviewed_by", "organizations", ["reviewed_by_org_id"], ["id"])
    inv_indexes = {i["name"] for i in sa.inspect(bind).get_indexes("inventory")}
    for name, col in [("ix_inventory_is_sample", "is_sample"), ("ix_inventory_report_status", "report_status")]:
        if name not in inv_indexes:
            op.create_index(name, "inventory", [col])
    op.execute("UPDATE inventory SET is_sample = (SELECT is_sample FROM organizations WHERE organizations.id = inventory.organization_id)")

    if "organization_verification_events" not in sa.inspect(bind).get_table_names():
      op.create_table(
        "organization_verification_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("old_status", sa.String(30), nullable=False),
        sa.Column("new_status", sa.String(30), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
      )
    event_indexes = {i["name"] for i in sa.inspect(bind).get_indexes("organization_verification_events")}
    if "ix_organization_verification_events_organization_id" not in event_indexes:
        op.create_index("ix_organization_verification_events_organization_id", "organization_verification_events", ["organization_id"])
    if "ix_organization_verification_events_actor_id" not in event_indexes:
        op.create_index("ix_organization_verification_events_actor_id", "organization_verification_events", ["actor_id"])
    if "industrial_areas" not in sa.inspect(bind).get_table_names():
      op.create_table(
        "industrial_areas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("city", sa.String(100), nullable=False, server_default="Nagpur"),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
      )
    if "ix_industrial_areas_name" not in {i["name"] for i in sa.inspect(bind).get_indexes("industrial_areas") }:
        op.create_index("ix_industrial_areas_name", "industrial_areas", ["name"])
    areas=sa.table("industrial_areas", sa.column("name",sa.String), sa.column("city",sa.String), sa.column("latitude",sa.Float), sa.column("longitude",sa.Float), sa.column("active",sa.Boolean), sa.column("created_at",sa.DateTime(timezone=True)))
    from datetime import datetime, timezone
    seed_rows=[
        {"name":"MIHAN","city":"Nagpur","latitude":21.052,"longitude":79.047,"active":True,"created_at":datetime.now(timezone.utc)},
        {"name":"Hingna MIDC","city":"Nagpur","latitude":21.079,"longitude":78.978,"active":True,"created_at":datetime.now(timezone.utc)},
        {"name":"Butibori MIDC","city":"Nagpur","latitude":20.941,"longitude":79.004,"active":True,"created_at":datetime.now(timezone.utc)},
        {"name":"Kalmeshwar MIDC","city":"Nagpur","latitude":21.235,"longitude":78.914,"active":True,"created_at":datetime.now(timezone.utc)},
    ]
    for row in seed_rows:
        exists = bind.execute(sa.text("SELECT 1 FROM industrial_areas WHERE lower(name)=lower(:name)"), {"name":row["name"]}).first()
        if not exists:
            op.bulk_insert(areas,[row])

def downgrade():
    op.drop_index("ix_industrial_areas_name", table_name="industrial_areas")
    op.drop_table("industrial_areas")
    op.drop_index("ix_organization_verification_events_actor_id", table_name="organization_verification_events")
    op.drop_index("ix_organization_verification_events_organization_id", table_name="organization_verification_events")
    op.drop_table("organization_verification_events")
    op.drop_index("ix_inventory_report_status", table_name="inventory")
    op.drop_index("ix_inventory_is_sample", table_name="inventory")
    with op.batch_alter_table("inventory") as batch:
        batch.drop_constraint("fk_inventory_reviewed_by", type_="foreignkey")
        batch.drop_constraint("fk_inventory_reported_by", type_="foreignkey")
        for col in ["reviewed_at","reviewed_by_org_id","reported_by_org_id","report_reason","report_status","is_sample"]: batch.drop_column(col)
    op.drop_index("ix_organizations_gstin", table_name="organizations")
    op.drop_index("ix_organizations_verification_status", table_name="organizations")
    op.drop_index("ix_organizations_industry_category", table_name="organizations")
    with op.batch_alter_table("organizations") as batch:
        batch.drop_constraint("fk_organizations_verified_by", type_="foreignkey")
        for col in ["verified_by_id","verified_at","verification_notes","verification_status","business_registration","gstin","industry_category"]: batch.drop_column(col)
