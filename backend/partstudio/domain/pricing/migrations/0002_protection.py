from django.db import migrations

FORWARD = """
CREATE TRIGGER offer_kept BEFORE DELETE ON pricing_offer
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Offers cannot be deleted');
CREATE TRIGGER offer_price_permanent BEFORE UPDATE OR DELETE ON pricing_offerprice
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Offered prices cannot be changed or deleted');
CREATE TRIGGER purchase_kept BEFORE DELETE ON pricing_purchase
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Purchases cannot be deleted');
"""
BACKWARD = """
DROP TRIGGER purchase_kept ON pricing_purchase;
DROP TRIGGER offer_price_permanent ON pricing_offerprice;
DROP TRIGGER offer_kept ON pricing_offer;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("pricing", "0001_initial"),
        ("audit", "0002_protection"),
    ]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
