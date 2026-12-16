"""Database rules that Django model fields cannot express.

1. Composite foreign keys: they make the database itself check that, for example,
   the landlord on a tenancy is the listing's owner, or that only the tenant can submit rent.
2. The no-overlap rule for tenancies on the same listing.
3. Triggers that keep related rows consistent (photo limit, boost cache, chat order,
   rent month status, no visits or chats on your own listing).

Each step has a reverse, so `migrate rentals 0001` removes them cleanly.
"""
from django.db import migrations

COMPOSITE_FKS = [
    # (table, constraint name, columns, referenced table, referenced columns, on delete)
    ("properties", "properties_society_in_area_fk", "society_id, area_id", "societies", "id, area_id", "RESTRICT"),
    ("payments", "payments_payer_is_owner_fk", "property_id, user_id", "properties", "id, owner_id", "RESTRICT"),
    ("payments", "payments_plan_kind_fk", "pricing_plan_id, plan_kind", "pricing_plans", "id, kind", "RESTRICT"),
    ("property_boosts", "property_boosts_payment_fk", "payment_id, property_id, payment_kind",
     "payments", "id, property_id, plan_kind", "RESTRICT"),
    ("tenancies", "tenancies_landlord_is_owner_fk", "property_id, landlord_id", "properties", "id, owner_id", "RESTRICT"),
    ("tenancies", "tenancies_visit_fk", "visit_request_id, property_id, tenant_id",
     "visit_requests", "id, property_id, requester_id", "RESTRICT"),
    ("rent_payments", "rent_payments_installment_fk", "installment_id, tenancy_id",
     "rent_installments", "id, tenancy_id", "RESTRICT"),
    ("rent_payments", "rent_payments_submitter_is_tenant_fk", "tenancy_id, submitted_by_id",
     "tenancies", "id, tenant_id", "RESTRICT"),
    ("rent_payments", "rent_payments_reviewer_is_landlord_fk", "tenancy_id, reviewed_by_id",
     "tenancies", "id, landlord_id", "RESTRICT"),
    ("conversations", "conversations_landlord_is_owner_fk", "property_id, landlord_id",
     "properties", "id, owner_id", "CASCADE"),
]


def composite_fk_ops():
    return [
        migrations.RunSQL(
            sql=f"ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY ({cols}) "
                f"REFERENCES {ref} ({ref_cols}) ON DELETE {on_delete};",
            reverse_sql=f"ALTER TABLE {table} DROP CONSTRAINT {name};",
        )
        for table, name, cols, ref, ref_cols, on_delete in COMPOSITE_FKS
    ]


TENANCY_NO_OVERLAP = migrations.RunSQL(
    sql="""
        ALTER TABLE tenancies ADD CONSTRAINT tenancies_no_overlap EXCLUDE USING gist (
            property_id WITH =,
            daterange(start_month, (end_month + interval '1 month')::date, '[)') WITH &&
        ) WHERE (status <> 'cancelled');
    """,
    reverse_sql="ALTER TABLE tenancies DROP CONSTRAINT tenancies_no_overlap;",
)

TRIGGERS = migrations.RunSQL(
    sql="""
    -- Max 10 photos per listing. Locks the listing row so two uploads can't both be #11.
    CREATE FUNCTION trg_property_media_limit() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.media_type = 'photo' THEN
            PERFORM 1 FROM properties WHERE id = NEW.property_id FOR UPDATE;
            IF (SELECT count(*) FROM property_media
                 WHERE property_id = NEW.property_id AND media_type = 'photo'
                   AND id IS DISTINCT FROM NEW.id) >= 10 THEN
                RAISE EXCEPTION 'A listing can have at most 10 photos' USING ERRCODE = 'check_violation';
            END IF;
        END IF;
        RETURN NEW;
    END $$;
    CREATE TRIGGER property_media_limit BEFORE INSERT OR UPDATE OF property_id, media_type ON property_media
        FOR EACH ROW EXECUTE FUNCTION trg_property_media_limit();

    -- properties.boosted_until always equals the latest boost end.
    CREATE FUNCTION trg_property_boosts_sync() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE pid bigint := COALESCE(NEW.property_id, OLD.property_id);
    BEGIN
        UPDATE properties
           SET boosted_until = (SELECT max(ends_at) FROM property_boosts WHERE property_id = pid)
         WHERE id = pid;
        RETURN NULL;
    END $$;
    CREATE TRIGGER property_boosts_sync AFTER INSERT OR UPDATE OR DELETE ON property_boosts
        FOR EACH ROW EXECUTE FUNCTION trg_property_boosts_sync();

    -- Nobody can request a visit to, or start a chat as a customer on, their own listing.
    CREATE FUNCTION trg_not_own_listing() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE uid bigint;
    BEGIN
        IF TG_TABLE_NAME = 'visit_requests' THEN
            uid := NEW.requester_id;
        ELSE
            uid := NEW.customer_id;
        END IF;
        IF EXISTS (SELECT 1 FROM properties WHERE id = NEW.property_id AND owner_id = uid) THEN
            RAISE EXCEPTION 'Owners cannot do this on their own listing' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END $$;
    CREATE TRIGGER visit_requests_not_own BEFORE INSERT ON visit_requests
        FOR EACH ROW EXECUTE FUNCTION trg_not_own_listing();
    CREATE TRIGGER conversations_not_own BEFORE INSERT ON conversations
        FOR EACH ROW EXECUTE FUNCTION trg_not_own_listing();

    -- Message sender must be one of the two people in the conversation.
    CREATE FUNCTION trg_messages_check() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM conversations c
                        WHERE c.id = NEW.conversation_id AND NEW.sender_id IN (c.landlord_id, c.customer_id)) THEN
            RAISE EXCEPTION 'Sender is not part of this conversation' USING ERRCODE = 'foreign_key_violation';
        END IF;
        RETURN NEW;
    END $$;
    CREATE TRIGGER messages_check BEFORE INSERT OR UPDATE OF conversation_id, sender_id ON messages
        FOR EACH ROW EXECUTE FUNCTION trg_messages_check();

    -- Keep conversations.last_message_at current (sorts the Chats list).
    CREATE FUNCTION trg_messages_touch() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        UPDATE conversations
           SET last_message_at = GREATEST(COALESCE(last_message_at, NEW.created_at), NEW.created_at)
         WHERE id = NEW.conversation_id;
        RETURN NULL;
    END $$;
    CREATE TRIGGER messages_touch AFTER INSERT ON messages
        FOR EACH ROW EXECUTE FUNCTION trg_messages_touch();

    -- Month tile follows the payment: pending -> Awaiting, confirmed -> Paid, rejected -> Due.
    CREATE FUNCTION trg_rent_payments_sync() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'UPDATE' AND NEW.status IS NOT DISTINCT FROM OLD.status THEN
            RETURN NULL;
        END IF;
        UPDATE rent_installments
           SET status = CASE NEW.status WHEN 'pending' THEN 'awaiting_confirmation'
                                        WHEN 'confirmed' THEN 'paid' ELSE 'due' END,
               paid_at = CASE NEW.status WHEN 'confirmed' THEN COALESCE(NEW.reviewed_at, now()) END,
               updated_at = now()
         WHERE id = NEW.installment_id;
        RETURN NULL;
    END $$;
    CREATE TRIGGER rent_payments_sync AFTER INSERT OR UPDATE OF status ON rent_payments
        FOR EACH ROW EXECUTE FUNCTION trg_rent_payments_sync();
    """,
    reverse_sql="""
    DROP TRIGGER IF EXISTS rent_payments_sync ON rent_payments;      DROP FUNCTION IF EXISTS trg_rent_payments_sync();
    DROP TRIGGER IF EXISTS messages_touch ON messages;               DROP FUNCTION IF EXISTS trg_messages_touch();
    DROP TRIGGER IF EXISTS messages_check ON messages;               DROP FUNCTION IF EXISTS trg_messages_check();
    DROP TRIGGER IF EXISTS conversations_not_own ON conversations;
    DROP TRIGGER IF EXISTS visit_requests_not_own ON visit_requests; DROP FUNCTION IF EXISTS trg_not_own_listing();
    DROP TRIGGER IF EXISTS property_boosts_sync ON property_boosts;  DROP FUNCTION IF EXISTS trg_property_boosts_sync();
    DROP TRIGGER IF EXISTS property_media_limit ON property_media;   DROP FUNCTION IF EXISTS trg_property_media_limit();
    """,
)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_initial"),
        ("listings", "0001_initial"),
        ("billing", "0001_initial"),
        ("matching", "0001_initial"),
        ("rentals", "0001_initial"),
        ("communication", "0001_initial"),
    ]

    operations = [*composite_fk_ops(), TENANCY_NO_OVERLAP, TRIGGERS]
