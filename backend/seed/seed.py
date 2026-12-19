from app.database import Base, engine, SessionLocal
from app.models import Organization, Inventory, SparePartRequest, SupplierResponse
from app.security import hash_password
from sqlalchemy import select

Base.metadata.create_all(bind=engine)
db=SessionLocal()
if db.scalar(select(Organization).where(Organization.email=="factory@sparelink.demo")):
    if not db.scalar(select(Organization).where(Organization.email=="admin@sparelink.demo")):
        db.add(Organization(name="[SAMPLE] SpareLink Demo Admin",contact_person="Platform Admin",email="admin@sparelink.demo",password_hash=hash_password("SpareLink123!"),phone="+91 712 555 1099",organization_type="admin",address="Nagpur",city="Nagpur",industrial_area="MIHAN",latitude=21.052,longitude=79.047,is_sample=True)); db.commit()
    print("Demo data already present"); db.close(); raise SystemExit(0)
locations=[("MIHAN",21.052,79.047),("Hingna MIDC",21.079,78.978),("Butibori MIDC",20.941,79.004),("Kalmeshwar MIDC",21.235,78.914)]
factories=["Vidarbha Precision Works","MIHAN Aero Components","Orange City Packaging","Butibori Process Systems","Nagpur Agro Machinery","Hingna Auto Assemblies","Central India Pumps","Kalmeshwar Food Equipment"]
suppliers=["Deccan Industrial Spares","Nagpur Bearing House","Vidarbha Automation Supply","MIDC Machine Mart","Central Hydraulics & Motors"]
orgs=[]
for ix,name in enumerate(factories+suppliers):
    area,lat,lon=locations[ix%4]; role="factory" if ix<8 else "supplier"; email=("factory" if ix==0 else "supplier" if ix==8 else f"{role}{ix+1}")+"@sparelink.demo"
    industry="Automotive components" if "Auto" in name or "Precision" in name else "Aerospace" if "Aero" in name else "Packaging" if "Packaging" in name else "Industrial machinery"
    o=Organization(name="[SAMPLE] "+name,contact_person="Demo Contact",email=email,password_hash=hash_password("SpareLink123!"),phone=f"+91 712 555 {1000+ix}",organization_type=role,industry_category=industry,address=f"Plot {ix+10}, {area}",city="Nagpur",industrial_area=area,latitude=lat+(ix%2)*.002,longitude=lon+(ix%3)*.002,is_sample=True); db.add(o); orgs.append(o)
db.commit()
admin=Organization(name="[SAMPLE] SpareLink Demo Admin",contact_person="Platform Admin",email="admin@sparelink.demo",password_hash=hash_password("SpareLink123!"),phone="+91 712 555 1099",organization_type="admin",address="Nagpur",city="Nagpur",industrial_area="MIHAN",latitude=21.052,longitude=79.047,is_sample=True); db.add(admin); db.commit()
parts=[("Deep Groove Ball Bearing","Bearing","SKF","6205-2RS","25 mm bore, 52 mm OD, sealed",620),("Proximity Sensor","Sensor","Omron","E2E-X5ME1","M18 inductive, 5 mm sensing",2450),("Conveyor Belt","Conveyor","Fenner","CB-600-EP","600 mm width, EP 400/3",9200),("Solenoid Valve","Valve","Festo","VUVG-L10","24V DC, 1/4 inch port",3850),("Three Phase Motor","Motor","Crompton","IE3-2.2KW","2.2 kW, 1440 rpm, 415V",18400),("Centrifugal Pump","Pump","Kirloskar","KDS-35","3 HP, 50 mm suction",12700),("Hydraulic Cylinder Seal Kit","Hydraulic","Parker","HCS-50","50 mm bore NBR kit",1850),("Limit Switch","Electrical","Siemens","3SE5112","IP66 roller lever",1450),("Pressure Transmitter","Sensor","Wika","A-10-10B","0-10 bar, 4-20 mA",6800),("Pillow Block Bearing","Bearing","NTN","UCP 205","25 mm shaft, cast housing",1150)]
for n in range(50):
    p=parts[n%len(parts)]; owner=orgs[8+(n%5)] if n%4 else orgs[n%8]
    db.add(Inventory(organization_id=owner.id,is_sample=True,name=p[0],category=p[1],manufacturer=p[2],part_number=p[3],description=f"Sample demonstration stock for Vidarbha industrial users. {p[0]}.",specifications=p[4],quantity=2+n%19,unit="piece",condition=["New","Used","Refurbished"][n%3],price=p[5]*(1+(n%3)*.08),location=owner.industrial_area,available=True))
db.commit()
urgencies=["Critical","High","Normal","High","Critical","Normal","High","Normal","Critical","Normal"]
for n in range(10):
    factory=orgs[n%8]; part=parts[n%len(parts)]
    r=SparePartRequest(factory_id=factory.id,required_part=f"{part[0]} {part[3]}",quantity=2+n%4,specifications=part[4],urgency=urgencies[n],max_budget=part[5]*1.2,description="[SAMPLE] Seeded demonstration request",status="Pending"); db.add(r); db.flush()
    supplier=orgs[8+n%5]; db.add(SupplierResponse(request_id=r.id,supplier_id=supplier.id,status="Pending"))
db.commit(); db.close(); print("Seeded 8 factories, 5 suppliers, 50 items and 10 sample requests.")
