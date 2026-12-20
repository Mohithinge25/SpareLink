from contextlib import asynccontextmanager
from math import radians, sin, cos, sqrt, atan2
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from rapidfuzz import fuzz
from pathlib import Path
from datetime import datetime, timezone
import csv, io, json, urllib.request, uuid
from openpyxl import load_workbook
from app.database import Base, engine, get_db, SessionLocal
from app.models import Organization, Inventory, SparePartRequest, SupplierResponse, Transaction, Notification, SearchHistory, OrganizationVerificationEvent, IndustrialArea
from app.schemas import RegisterIn, LoginIn, InventoryIn, RequestIn, StatusIn, ChatIn, VerificationReviewIn, InventoryReportIn, InventoryReportReviewIn, IndustrialAreaIn
from app.security import hash_password, verify_password, token_for, current_user, roles
from app.core.config import settings

@asynccontextmanager
async def lifespan(app):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    # Local SQLite remains frictionless. Render upgrades the deployed database
    # with Alembic in the startup command before Uvicorn launches.
    if settings.environment.lower() != "production":
        Base.metadata.create_all(bind=engine)
    db=SessionLocal()
    for name,lat,lon in [("MIHAN",21.052,79.047),("Hingna MIDC",21.079,78.978),("Butibori MIDC",20.941,79.004),("Kalmeshwar MIDC",21.235,78.914)]:
        if not db.scalar(select(IndustrialArea).where(func.lower(IndustrialArea.name)==name.lower())): db.add(IndustrialArea(name=name,city="Nagpur",latitude=lat,longitude=lon,active=True))
    db.commit(); db.close()
    yield
app = FastAPI(title="SpareLink API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.cors_origins.split(",")], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
UPLOAD_DIR=Path(__file__).resolve().parents[1]/"uploads"
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR, check_dir=False), name="uploads")
SUPPLIER_TYPES=("supplier","dealer","manufacturer","repair_shop")

def org_json(o, include_private=False):
    trust="Fictional demonstration organization" if o.is_sample else {"Verified":"Verified organization","Pending Verification":"Real organization · pending review","Rejected":"Real organization · verification rejected"}.get(o.verification_status,"Real organization · unverified")
    data={"id":o.id,"name":o.name,"organization_type":o.organization_type,"industry_category":o.industry_category,"city":o.city,"industrial_area":o.industrial_area,"latitude":o.latitude,"longitude":o.longitude,"is_sample":o.is_sample,"verification_status":o.verification_status,"trust_label":trust}
    if include_private: data.update({"contact_person":o.contact_person,"email":o.email,"phone":o.phone,"address":o.address,"gstin":o.gstin,"business_registration":o.business_registration,"verification_notes":o.verification_notes})
    return data
def inv_json(i, distance=None, score=None):
    d={"id":i.id,"organization_id":i.organization_id,"name":i.name,"category":i.category,"manufacturer":i.manufacturer,"part_number":i.part_number,"description":i.description,"specifications":i.specifications,"quantity":i.quantity,"unit":i.unit,"condition":i.condition,"price":i.price,"location":i.location,"image_url":i.image_url,"available":i.available,"is_sample":i.is_sample,"trust_label":"Fictional demonstration listing" if i.is_sample else "Organization supplied listing","report_status":i.report_status,"organization":org_json(i.organization)}
    if distance is not None: d["distance_km"]=round(distance,1)
    if score is not None: d["match_score"]=score
    return d
def request_json(r, db):
    factory=db.get(Organization,r.factory_id)
    return {"id":r.id,"factory_id":r.factory_id,"factory":org_json(factory) if factory else None,"is_sample":bool(factory.is_sample) if factory else False,"inventory_id":r.inventory_id,"required_part":r.required_part,"quantity":r.quantity,"specifications":r.specifications,"urgency":r.urgency,"max_budget":r.max_budget,"delivery_date":r.delivery_date,"description":r.description,"status":r.status,"created_at":r.created_at.isoformat(),"responses":[{"id":x.id,"supplier_id":x.supplier_id,"supplier":org_json(db.get(Organization,x.supplier_id)),"status":x.status,"message":x.message} for x in db.scalars(select(SupplierResponse).where(SupplierResponse.request_id==r.id)).all()]}
def distance(a,b):
    R=6371; p1,p2=radians(a.latitude),radians(b.latitude); dp=radians(b.latitude-a.latitude); dl=radians(b.longitude-a.longitude)
    x=sin(dp/2)**2+cos(p1)*cos(p2)*sin(dl/2)**2
    return R*2*atan2(sqrt(x),sqrt(1-x))
def match_score(query, item):
    stop={"need","needs","needed","find","show","please","a","an","the","for","nearby","available","part","parts","spare","urgently","urgent","industrial"}
    tokens=[t for t in query.lower().replace("-"," ").split() if len(t)>1 and t not in stop]
    if not tokens: tokens=query.lower().split()
    fields=[item.name,item.part_number,item.category,item.manufacturer,item.description,item.specifications]
    part_number=item.part_number.lower().replace("-"," ")
    score=0
    for token in tokens:
        if len(token)>=3 and token in part_number: score=100
    hay=" ".join(fields).lower()
    present=sum(1 for token in tokens if token in hay)
    score=max(score,int(70*present/len(tokens)))
    if item.category.lower() in tokens or any(t in item.name.lower().split() for t in tokens): score+=15
    normalized=" ".join(tokens)
    fuzzy=max((fuzz.ratio(normalized,str(field).lower()) for field in fields[:4]),default=0)
    score=max(score,int(fuzzy*.75))
    return min(99,int(score))
def gemini_expand_query(query):
    if not settings.gemini_api_key: return query
    try:
        prompt="Extract concise searchable part names, part numbers, brands, categories, and specification terms from this industrial spare-parts request. Return keywords only; do not claim compatibility. Request: "+query
        req=urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key="+settings.gemini_api_key,data=json.dumps({"contents":[{"parts":[{"text":prompt}]}]}).encode(),headers={"Content-Type":"application/json"})
        payload=json.loads(urllib.request.urlopen(req,timeout=4).read())
        return payload["candidates"][0]["content"]["parts"][0]["text"].strip() or query
    except Exception: return query
def notify(db, oid, message, kind="info"):
    db.add(Notification(organization_id=oid,message=message,kind=kind))

@app.get("/api/health")
def health(): return {"status":"ok","service":"SpareLink API"}
@app.get("/api/public/stats")
def public_stats(db:Session=Depends(get_db)):
    real_orgs=Organization.is_sample==False
    return {"organizations":db.scalar(select(func.count()).select_from(Organization).where(Organization.organization_type!="admin")),"inventory":db.scalar(select(func.count()).select_from(Inventory).where(Inventory.available==True,Inventory.quantity>0)),"requests":db.scalar(select(func.count()).select_from(SparePartRequest)),"verified_organizations":db.scalar(select(func.count()).select_from(Organization).where(real_orgs,Organization.verification_status=="Verified")),"unverified_organizations":db.scalar(select(func.count()).select_from(Organization).where(real_orgs,Organization.verification_status!="Verified")),"real_inventory":db.scalar(select(func.count()).select_from(Inventory).where(Inventory.is_sample==False,Inventory.available==True,Inventory.quantity>0)),"sample_inventory":db.scalar(select(func.count()).select_from(Inventory).where(Inventory.is_sample==True,Inventory.available==True,Inventory.quantity>0)),"real_requests":db.scalar(select(func.count()).select_from(SparePartRequest).join(Organization,SparePartRequest.factory_id==Organization.id).where(Organization.is_sample==False)),"sample_requests":db.scalar(select(func.count()).select_from(SparePartRequest).join(Organization,SparePartRequest.factory_id==Organization.id).where(Organization.is_sample==True))}
@app.post("/api/auth/register")
def register(data:RegisterIn, db:Session=Depends(get_db)):
    if data.organization_type not in ("factory",)+SUPPLIER_TYPES: raise HTTPException(422,"Choose factory, manufacturer, dealer, or repair shop")
    if db.scalar(select(Organization).where(Organization.email==data.email)): raise HTTPException(409,"Email already registered")
    if data.gstin and db.scalar(select(Organization).where(Organization.gstin==data.gstin)): raise HTTPException(409,"GSTIN is already associated with an account")
    values=data.model_dump(exclude={"password"})
    area=db.scalar(select(IndustrialArea).where(func.lower(IndustrialArea.name)==data.industrial_area.lower())) if data.industrial_area else None
    if area:
        if area.latitude is not None: values["latitude"]=area.latitude
        if area.longitude is not None: values["longitude"]=area.longitude
    org=Organization(**values,password_hash=hash_password(data.password),is_sample=False,verification_status="Unverified"); db.add(org); db.commit(); db.refresh(org)
    return {"access_token":token_for(org),"token_type":"bearer","user":org_json(org,True)}
@app.post("/api/auth/login")
def login(data:LoginIn, db:Session=Depends(get_db)):
    org=db.scalar(select(Organization).where(Organization.email==data.email))
    if not org or not verify_password(data.password,org.password_hash): raise HTTPException(401,"Incorrect email or password")
    return {"access_token":token_for(org),"token_type":"bearer","user":org_json(org,True)}
@app.get("/api/auth/me")
def me(user=Depends(current_user)): return org_json(user,True)
@app.put("/api/profile")
def profile(data:dict, db:Session=Depends(get_db), user=Depends(current_user)):
    old_status=user.verification_status
    if "gstin" in data:
        gstin=(data["gstin"] or "").strip().upper() or None
        if gstin and len(gstin)!=15: raise HTTPException(422,"GSTIN must contain 15 characters")
        if gstin and db.scalar(select(Organization).where(Organization.gstin==gstin,Organization.id!=user.id)): raise HTTPException(409,"GSTIN is already associated with another account")
        data["gstin"]=gstin
    for key in ["name","contact_person","phone","address","city","industrial_area","latitude","longitude","industry_category","gstin","business_registration"]:
        if key in data: setattr(user,key,data[key])
    if old_status=="Verified" and any(k in data for k in ["name","industry_category","gstin","business_registration","address","phone","industrial_area","city"]):
        user.verification_status="Unverified"; user.verified_at=None; user.verified_by_id=None
        db.add(OrganizationVerificationEvent(organization_id=user.id,actor_id=user.id,old_status=old_status,new_status="Unverified",notes="Organization details changed; verification required again"))
    db.commit(); db.refresh(user); return org_json(user,True)

@app.get("/api/industrial-areas")
def industrial_areas(db:Session=Depends(get_db)):
    return [{"id":a.id,"name":a.name,"city":a.city,"latitude":a.latitude,"longitude":a.longitude} for a in db.scalars(select(IndustrialArea).where(IndustrialArea.active==True).order_by(IndustrialArea.name)).all()]

@app.get("/api/organizations/{org_id}/public")
def public_organization(org_id:int,db:Session=Depends(get_db)):
    org=db.get(Organization,org_id)
    if not org or org.organization_type=="admin": raise HTTPException(404,"Organization not found")
    listings=db.scalars(select(Inventory).where(Inventory.organization_id==org_id,Inventory.available==True,Inventory.quantity>0).order_by(Inventory.updated_at.desc())).all()
    return {"organization":org_json(org),"inventory":[inv_json(i) for i in listings]}

@app.get("/api/organizations/{org_id}/contact")
def organization_contact(org_id:int,db:Session=Depends(get_db),user=Depends(current_user)):
    org=db.get(Organization,org_id)
    if not org: raise HTTPException(404,"Organization not found")
    allowed=user.organization_type=="admin" or user.id==org.id
    if not allowed:
        allowed=db.scalar(select(func.count()).select_from(SupplierResponse).join(SparePartRequest,SupplierResponse.request_id==SparePartRequest.id).where(SupplierResponse.status=="Accepted",((SparePartRequest.factory_id==user.id)&(SupplierResponse.supplier_id==org_id))|((SparePartRequest.factory_id==org_id)&(SupplierResponse.supplier_id==user.id))))>0
        allowed=allowed or db.scalar(select(func.count()).select_from(Transaction).where(((Transaction.factory_id==user.id)&(Transaction.supplier_id==org_id))|((Transaction.factory_id==org_id)&(Transaction.supplier_id==user.id))))>0
    if not allowed: raise HTTPException(403,"Contact details are shared only with an organization on a request or order")
    return {"organization_id":org.id,"contact_person":org.contact_person,"email":org.email,"phone":org.phone}

@app.post("/api/organizations/me/verification")
def submit_verification(db:Session=Depends(get_db),user=Depends(current_user)):
    if user.is_sample: raise HTTPException(403,"Sample organizations cannot submit verification")
    if user.verification_status=="Verified": raise HTTPException(409,"This organization is already verified")
    old=user.verification_status; user.verification_status="Pending Verification"; user.verification_notes=""
    db.add(OrganizationVerificationEvent(organization_id=user.id,actor_id=user.id,old_status=old,new_status=user.verification_status,notes="Submitted for admin review")); db.commit()
    return org_json(user,True)

@app.get("/api/inventory")
def inventory(q:Optional[str]=None,category:Optional[str]=None,condition:Optional[str]=None,area:Optional[str]=None,owner:Optional[int]=None,db:Session=Depends(get_db),user=Depends(current_user)):
    stmt=select(Inventory).where(Inventory.available==True)
    if user.organization_type!="admin": stmt=stmt.where(Inventory.is_sample==user.is_sample)
    if owner: stmt=stmt.where(Inventory.organization_id==owner)
    if category: stmt=stmt.where(Inventory.category.ilike(f"%{category}%"))
    if condition: stmt=stmt.where(Inventory.condition==condition)
    if area: stmt=stmt.join(Organization,Inventory.organization_id==Organization.id).where(Organization.industrial_area.ilike(f"%{area}%"))
    rows=db.scalars(stmt).all()
    if q:
        db.add(SearchHistory(organization_id=user.id,query=q)); db.commit()
        rows=sorted(((match_score(q,i),i) for i in rows),key=lambda x:x[0],reverse=True)
        return [inv_json(i, distance(user,i.organization), score) for score,i in rows if score>=25]
    return [inv_json(i,distance(user,i.organization)) for i in rows]
@app.post("/api/inventory")
def add_inventory(data:InventoryIn,db:Session=Depends(get_db),user=Depends(current_user)):
    if user.organization_type!="factory" and user.organization_type not in SUPPLIER_TYPES: raise HTTPException(403,"Only industrial organizations can list inventory")
    values=data.model_dump(); values["location"]=values.get("location") or user.industrial_area
    i=Inventory(**values,organization_id=user.id,is_sample=user.is_sample); db.add(i); db.commit(); db.refresh(i); return inv_json(i)
@app.put("/api/inventory/{iid}")
def edit_inventory(iid:int,data:InventoryIn,db:Session=Depends(get_db),user=Depends(current_user)):
    i=db.get(Inventory,iid)
    if not i: raise HTTPException(404,"Inventory item not found")
    if i.organization_id!=user.id and user.organization_type!="admin": raise HTTPException(403,"You can only edit your organization inventory")
    for k,v in data.model_dump().items(): setattr(i,k,v)
    db.commit(); db.refresh(i); return inv_json(i)
@app.delete("/api/inventory/{iid}")
def delete_inventory(iid:int,db:Session=Depends(get_db),user=Depends(current_user)):
    i=db.get(Inventory,iid)
    if not i: raise HTTPException(404,"Inventory item not found")
    if i.organization_id!=user.id and user.organization_type!="admin": raise HTTPException(403,"You can only delete your organization inventory")
    db.delete(i); db.commit(); return {"deleted":True}
@app.post("/api/inventory/upload-csv")
def upload_csv(file:UploadFile=File(...),db:Session=Depends(get_db),user=Depends(current_user)):
    if user.organization_type!="factory" and user.organization_type not in SUPPLIER_TYPES: raise HTTPException(403,"Only industrial organizations can import inventory")
    try:
        raw=file.file.read(10*1024*1024+1)
        if len(raw)>10*1024*1024: raise HTTPException(413,"Inventory file must be 10 MB or smaller")
        suffix=Path(file.filename or "").suffix.lower()
        if suffix==".csv": rows=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        elif suffix==".xlsx":
            sheet=load_workbook(io.BytesIO(raw),read_only=True,data_only=True).active
            values=sheet.iter_rows(values_only=True); headers=[str(x or "").strip().lower().replace(" ","_") for x in next(values,())]
            rows=[dict(zip(headers,r)) for r in values]
        else: raise HTTPException(415,"Upload a .csv or .xlsx inventory file")
        count=0
        for row in rows:
            norm={str(k).strip().lower().replace(" ","_"):v for k,v in row.items() if k}
            name=norm.get("name") or norm.get("part_name")
            if not name: continue
            db.add(Inventory(organization_id=user.id,is_sample=user.is_sample,name=str(name),category=str(norm.get("category") or "Other"),manufacturer=str(norm.get("manufacturer",norm.get("brand","")) or ""),part_number=str(norm.get("part_number","") or ""),description=str(norm.get("description","") or ""),specifications=str(norm.get("specifications","") or ""),quantity=max(0,int(norm.get("quantity") or 0)),unit=str(norm.get("unit") or "piece"),condition=str(norm.get("condition") or "New"),price=max(0,float(norm.get("price") or 0)),location=user.industrial_area)); count+=1
        db.commit(); return {"imported":count}
    except HTTPException: db.rollback(); raise
    except Exception as e: db.rollback(); raise HTTPException(422,f"Invalid inventory file: {e}")

@app.post("/api/inventory/{iid}/photo")
def upload_inventory_photo(iid:int,file:UploadFile=File(...),db:Session=Depends(get_db),user=Depends(current_user)):
    item=db.get(Inventory,iid)
    if not item: raise HTTPException(404,"Inventory item not found")
    if item.organization_id!=user.id and user.organization_type!="admin": raise HTTPException(403,"You can only add photos to your own listings")
    ext=Path(file.filename or "").suffix.lower()
    if ext not in {".jpg",".jpeg",".png",".webp"}: raise HTTPException(415,"Use a JPG, PNG, or WebP photo")
    content=file.file.read(5*1024*1024+1)
    if not content or len(content)>5*1024*1024: raise HTTPException(413,"Photo must be between 1 byte and 5 MB")
    valid=(ext in {".jpg",".jpeg"} and content.startswith(b"\xff\xd8\xff")) or (ext==".png" and content.startswith(b"\x89PNG\r\n\x1a\n")) or (ext==".webp" and content.startswith(b"RIFF") and content[8:12]==b"WEBP")
    if not valid: raise HTTPException(415,"File contents do not match a supported image format")
    filename=f"{uuid.uuid4().hex}{ext}"; UPLOAD_DIR.mkdir(parents=True,exist_ok=True); (UPLOAD_DIR/filename).write_bytes(content)
    item.image_url=f"/uploads/{filename}"; db.commit(); return {"image_url":item.image_url}

@app.get("/api/search")
def search(q:str,within_km:int=Query(50,ge=1,le=500),category:Optional[str]=None,area:Optional[str]=None,db:Session=Depends(get_db),user=Depends(current_user)):
    expanded=gemini_expand_query(q)
    stmt=select(Inventory).join(Organization,Inventory.organization_id==Organization.id).where(Inventory.available==True,Inventory.quantity>0,Inventory.organization_id!=user.id,Organization.organization_type.in_(["factory",*SUPPLIER_TYPES]),Inventory.is_sample==user.is_sample)
    if area: stmt=stmt.where(Organization.industrial_area.ilike(f"%{area}%"))
    items=db.scalars(stmt).all(); results=[]
    for i in items:
        d=distance(user,i.organization); score=max(match_score(q,i),match_score(expanded,i))
        if d<=within_km and score>=35 and (not category or category.lower() in i.category.lower()): results.append((score,d,i))
    results.sort(key=lambda x:(-x[0],x[1],-x[2].quantity))
    db.add(SearchHistory(organization_id=user.id,query=q)); db.commit()
    return {"query":q,"results":[inv_json(i,d,s) for s,d,i in results],"compatibility":"Unverified. Recommendation score reflects text relevance, not confirmed technical compatibility."}
@app.get("/api/organizations")
def organizations(db:Session=Depends(get_db),user=Depends(current_user)):
    rows=db.scalars(select(Organization).where(Organization.organization_type!="admin",Organization.is_sample==user.is_sample)).all(); return [{**org_json(o),"distance_km":round(distance(user,o),1)} for o in rows]

@app.post("/api/requests")
def create_request(data:RequestIn,db:Session=Depends(get_db),user=Depends(roles("factory"))):
    if data.inventory_id:
        item=db.get(Inventory,data.inventory_id)
        if not item or not item.available or item.quantity<=0: raise HTTPException(404,"Selected supplier listing is unavailable")
        if item.is_sample!=user.is_sample: raise HTTPException(403,"Sample and real organization inventory cannot be mixed")
        owner=db.get(Organization,item.organization_id)
        if not owner or owner.organization_type not in ["factory",*SUPPLIER_TYPES]: raise HTTPException(422,"Requests must target an inventory-owning organization")
        if data.supplier_id and data.supplier_id!=owner.id: raise HTTPException(422,"Provider does not own the selected inventory listing")
        supplier_id=owner.id
    else:
        supplier_id=data.supplier_id
        if supplier_id:
            owner=db.get(Organization,supplier_id)
            if not owner or owner.organization_type not in ["factory",*SUPPLIER_TYPES]: raise HTTPException(422,"Requests must be routed to a factory or supplier account")
            if owner.is_sample!=user.is_sample: raise HTTPException(403,"Sample and real organizations cannot transact with one another")
    r=SparePartRequest(**data.model_dump(exclude={"supplier_id"}),factory_id=user.id); db.add(r); db.flush()
    suppliers=[supplier_id] if supplier_id else [o.id for o in db.scalars(select(Organization).where(Organization.organization_type.in_(["factory",*SUPPLIER_TYPES]),Organization.is_sample==user.is_sample)).all()]
    for sid in suppliers:
        if sid==user.id: continue
        db.add(SupplierResponse(request_id=r.id,supplier_id=sid)); notify(db,sid,f"New {data.urgency.lower()} request: {data.required_part}","urgent" if data.urgency=="Critical" else "request")
    db.commit(); db.refresh(r); return request_json(r,db)
@app.get("/api/requests")
def requests(db:Session=Depends(get_db),user=Depends(current_user)):
    if user.organization_type=="admin": rows=db.scalars(select(SparePartRequest).order_by(SparePartRequest.created_at.desc())).all()
    elif user.organization_type in (*SUPPLIER_TYPES,"factory"):
        ids=select(SupplierResponse.request_id).where(SupplierResponse.supplier_id==user.id)
        stmt=select(SparePartRequest).where(SparePartRequest.id.in_(ids))
        if user.organization_type=="factory": stmt=select(SparePartRequest).where((SparePartRequest.factory_id==user.id)|(SparePartRequest.id.in_(ids)))
        rows=db.scalars(stmt.order_by(SparePartRequest.created_at.desc())).all()
    else: rows=[]
    result=[]
    for r in rows:
        item=request_json(r,db); item["is_incoming"]=r.factory_id!=user.id; result.append(item)
    return result
@app.patch("/api/requests/{rid}/respond")
def respond(rid:int,data:StatusIn,db:Session=Depends(get_db),user=Depends(roles(*SUPPLIER_TYPES,"factory"))):
    if data.status not in ["Accepted","Rejected"]: raise HTTPException(422,"Supplier response must be Accepted or Rejected")
    r=db.get(SparePartRequest,rid); resp=db.scalar(select(SupplierResponse).where(SupplierResponse.request_id==rid,SupplierResponse.supplier_id==user.id))
    if not r or not resp: raise HTTPException(404,"Request not found")
    if resp.status!="Pending" or r.status!="Pending": raise HTTPException(409,"This request has already been handled")
    resp.status=data.status; r.status=data.status
    notify(db,r.factory_id,f"{user.name} {data.status.lower()} your request for {r.required_part}","success" if data.status=="Accepted" else "info")
    if data.status=="Accepted":
        existing=db.scalar(select(Transaction).where(Transaction.request_id==rid))
        if not existing: db.add(Transaction(request_id=rid,factory_id=r.factory_id,supplier_id=user.id,status="Accepted"))
        for other in db.scalars(select(SupplierResponse).where(SupplierResponse.request_id==rid,SupplierResponse.supplier_id!=user.id,SupplierResponse.status=="Pending")).all(): other.status="Rejected"
    db.commit(); return request_json(r,db)
@app.patch("/api/requests/{rid}/status")
def request_status(rid:int,data:StatusIn,db:Session=Depends(get_db),user=Depends(current_user)):
    allowed={"Confirmed","Dispatched","Delivered","Cancelled"}
    if data.status not in allowed: raise HTTPException(422,"Invalid transaction status")
    r=db.get(SparePartRequest,rid); tx=db.scalar(select(Transaction).where(Transaction.request_id==rid))
    if not r or not tx: raise HTTPException(404,"Order not found")
    if user.id not in [r.factory_id,tx.supplier_id] and user.organization_type!="admin": raise HTTPException(403,"Not part of this order")
    transitions={"Accepted":["Confirmed","Cancelled"],"Confirmed":["Dispatched","Cancelled"],"Dispatched":["Delivered"]}
    if data.status not in transitions.get(tx.status,[]): raise HTTPException(409,f"Cannot move order from {tx.status} to {data.status}")
    if data.status=="Confirmed" and user.id!=r.factory_id: raise HTTPException(403,"Only the factory can confirm")
    if data.status=="Dispatched" and user.id!=tx.supplier_id: raise HTTPException(403,"Only the supplier can dispatch")
    if data.status=="Delivered" and user.id!=r.factory_id: raise HTTPException(403,"Only the factory can confirm delivery")
    tx.status=data.status; r.status=data.status; tx.updated_at=func.now()
    target=tx.factory_id if user.id==tx.supplier_id else tx.supplier_id; notify(db,target,f"Order for {r.required_part}: {data.status.lower()}","success")
    if data.status=="Delivered" and r.inventory_id:
        i=db.get(Inventory,r.inventory_id)
        if i: i.quantity=max(0,i.quantity-r.quantity); i.available=i.quantity>0
    db.commit(); return request_json(r,db)
@app.get("/api/transactions")
def transactions(db:Session=Depends(get_db),user=Depends(current_user)):
    stmt=select(Transaction).order_by(Transaction.updated_at.desc())
    if user.organization_type!="admin": stmt=stmt.where((Transaction.factory_id==user.id)|(Transaction.supplier_id==user.id))
    return [{"id":x.id,"request_id":x.request_id,"factory":org_json(db.get(Organization,x.factory_id)),"supplier":org_json(db.get(Organization,x.supplier_id)),"status":x.status,"created_at":x.created_at.isoformat()} for x in db.scalars(stmt).all()]
@app.get("/api/notifications")
def notifications(db:Session=Depends(get_db),user=Depends(current_user)):
    return [{"id":n.id,"message":n.message,"kind":n.kind,"read":n.read,"created_at":n.created_at.isoformat()} for n in db.scalars(select(Notification).where(Notification.organization_id==user.id).order_by(Notification.created_at.desc()).limit(50)).all()]

@app.get("/api/dashboard")
def dashboard(db:Session=Depends(get_db),user=Depends(current_user)):
    if user.organization_type=="admin":
        return {"organizations":db.scalar(select(func.count()).select_from(Organization).where(Organization.organization_type!="admin",Organization.is_sample==False)),"sample_organizations":db.scalar(select(func.count()).select_from(Organization).where(Organization.is_sample==True,Organization.organization_type!="admin")),"verified_organizations":db.scalar(select(func.count()).select_from(Organization).where(Organization.is_sample==False,Organization.verification_status=="Verified")),"pending_verification":db.scalar(select(func.count()).select_from(Organization).where(Organization.is_sample==False,Organization.verification_status=="Pending Verification")),"real_inventory":db.scalar(select(func.count()).select_from(Inventory).where(Inventory.is_sample==False)),"sample_inventory":db.scalar(select(func.count()).select_from(Inventory).where(Inventory.is_sample==True)),"inventory":db.scalar(select(func.count()).select_from(Inventory)),"requests":db.scalar(select(func.count()).select_from(SparePartRequest)),"real_requests":db.scalar(select(func.count()).select_from(SparePartRequest).join(Organization,SparePartRequest.factory_id==Organization.id).where(Organization.is_sample==False)),"sample_requests":db.scalar(select(func.count()).select_from(SparePartRequest).join(Organization,SparePartRequest.factory_id==Organization.id).where(Organization.is_sample==True)),"pending_reports":db.scalar(select(func.count()).select_from(Inventory).where(Inventory.report_status=="Pending Review")),"completed":db.scalar(select(func.count()).select_from(Transaction).where(Transaction.status=="Delivered")),"by_category":[{"name":n,"count":c} for n,c in db.execute(select(Inventory.category,func.count()).where(Inventory.is_sample==False).group_by(Inventory.category).order_by(func.count().desc()).limit(8)).all()],"sample_by_category":[{"name":n,"count":c} for n,c in db.execute(select(Inventory.category,func.count()).where(Inventory.is_sample==True).group_by(Inventory.category).order_by(func.count().desc()).limit(8)).all()]}
    if user.organization_type in SUPPLIER_TYPES:
        return {"inventory":db.scalar(select(func.count()).select_from(Inventory).where(Inventory.organization_id==user.id,Inventory.available==True)),"stock":db.scalar(select(func.coalesce(func.sum(Inventory.quantity),0)).where(Inventory.organization_id==user.id,Inventory.available==True)),"incoming":db.scalar(select(func.count()).select_from(SupplierResponse).where(SupplierResponse.supplier_id==user.id,SupplierResponse.status=="Pending")),"accepted":db.scalar(select(func.count()).select_from(Transaction).where(Transaction.supplier_id==user.id,Transaction.status.in_(["Accepted","Confirmed","Dispatched"]))),"completed":db.scalar(select(func.count()).select_from(Transaction).where(Transaction.supplier_id==user.id,Transaction.status=="Delivered"))}
    return {"inventory":db.scalar(select(func.count()).select_from(Inventory).where(Inventory.organization_id==user.id)),"active_requests":db.scalar(select(func.count()).select_from(SparePartRequest).where(SparePartRequest.factory_id==user.id,SparePartRequest.status.in_(["Pending","Accepted","Confirmed","Dispatched"]))),"incoming":db.scalar(select(func.count()).select_from(SupplierResponse).where(SupplierResponse.supplier_id==user.id,SupplierResponse.status=="Pending")),"accepted":db.scalar(select(func.count()).select_from(Transaction).where(Transaction.supplier_id==user.id,Transaction.status.in_(["Accepted","Confirmed","Dispatched"]))),"critical":db.scalar(select(func.count()).select_from(SparePartRequest).where(SparePartRequest.factory_id==user.id,SparePartRequest.urgency=="Critical",SparePartRequest.status=="Pending")),"nearby_suppliers":db.scalar(select(func.count()).select_from(Organization).where(Organization.organization_type=="supplier")),"completed":db.scalar(select(func.count()).select_from(Transaction).where(Transaction.factory_id==user.id,Transaction.status=="Delivered"))}

@app.post("/api/assistant")
def assistant(data:ChatIn,db:Session=Depends(get_db),user=Depends(current_user)):
    q=data.message.strip(); items=db.scalars(select(Inventory).where(Inventory.available==True,Inventory.quantity>0,Inventory.is_sample==user.is_sample)).all()
    found=sorted(((match_score(q,i),distance(user,i.organization),i) for i in items),key=lambda x:(-x[0],x[1]))
    results=[inv_json(i,d,s) for s,d,i in found if s>=35][:6]
    # Ground all availability claims in live database results. Optional Gemini enhances wording only.
    answer="I couldn't find a close inventory match in the current listings. Try a part number, brand, or category."
    if results: answer="Here are the closest available listings in SpareLink right now. Distances and stock are from the live inventory database."
    if settings.gemini_api_key and results:
        try:
            prompt="Write a concise answer using only these inventory records; do not infer compatibility or availability beyond the data. Records: "+json.dumps([{k:x[k] for k in ["name","part_number","organization","distance_km","quantity","condition","price","match_score"]} for x in results])+". User: "+q
            req=urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key="+settings.gemini_api_key,data=json.dumps({"contents":[{"parts":[{"text":prompt}]}]}).encode(),headers={"Content-Type":"application/json"})
            payload=json.loads(urllib.request.urlopen(req,timeout=5).read()); answer=payload["candidates"][0]["content"]["parts"][0]["text"]
        except Exception: pass
    return {"answer":answer,"results":results,"compatibility":"Unverified; recommendations are not a guarantee of technical compatibility."}

@app.get("/api/admin/organizations")
def admin_orgs(status:Optional[str]=None,include_samples:bool=False,db:Session=Depends(get_db),user=Depends(roles("admin"))):
    stmt=select(Organization).where(Organization.organization_type!="admin")
    if not include_samples: stmt=stmt.where(Organization.is_sample==False)
    if status and status!="All": stmt=stmt.where(Organization.verification_status==status)
    return [org_json(o,True) for o in db.scalars(stmt.order_by(Organization.created_at.desc())).all()]

@app.patch("/api/admin/organizations/{org_id}/verification")
def review_organization(org_id:int,data:VerificationReviewIn,db:Session=Depends(get_db),admin=Depends(roles("admin"))):
    if data.status not in ["Verified","Rejected"]: raise HTTPException(422,"Admin decision must be Verified or Rejected")
    if data.status=="Rejected" and not data.notes.strip(): raise HTTPException(422,"Provide a reason when rejecting an organization")
    org=db.get(Organization,org_id)
    if not org: raise HTTPException(404,"Organization not found")
    if org.is_sample: raise HTTPException(409,"Demonstration organizations cannot be verified")
    if org.verification_status!="Pending Verification": raise HTTPException(409,"Only pending organizations can be reviewed")
    old=org.verification_status; org.verification_status=data.status; org.verification_notes=data.notes.strip(); org.verified_by_id=admin.id; org.verified_at=datetime.now(timezone.utc) if data.status=="Verified" else None
    db.add(OrganizationVerificationEvent(organization_id=org.id,actor_id=admin.id,old_status=old,new_status=data.status,notes=org.verification_notes))
    notify(db,org.id,"Your organization verification was "+data.status.lower(),"success" if data.status=="Verified" else "info")
    db.commit(); db.refresh(org); return org_json(org,True)

@app.get("/api/admin/organizations/{org_id}/verification-history")
def verification_history(org_id:int,db:Session=Depends(get_db),admin=Depends(roles("admin"))):
    if not db.get(Organization,org_id): raise HTTPException(404,"Organization not found")
    rows=db.scalars(select(OrganizationVerificationEvent).where(OrganizationVerificationEvent.organization_id==org_id).order_by(OrganizationVerificationEvent.created_at.desc())).all()
    return [{"id":e.id,"actor":org_json(db.get(Organization,e.actor_id)),"old_status":e.old_status,"new_status":e.new_status,"notes":e.notes,"created_at":e.created_at.isoformat()} for e in rows]

@app.get("/api/admin/inventory-reports")
def inventory_reports(db:Session=Depends(get_db),admin=Depends(roles("admin"))):
    rows=db.scalars(select(Inventory).where(Inventory.report_status=="Pending Review").order_by(Inventory.updated_at.desc())).all()
    return [{**inv_json(i),"report_reason":i.report_reason,"reported_by":org_json(db.get(Organization,i.reported_by_org_id)) if i.reported_by_org_id else None} for i in rows]

@app.post("/api/inventory/{iid}/report")
def report_inventory(iid:int,data:InventoryReportIn,db:Session=Depends(get_db),user=Depends(current_user)):
    item=db.get(Inventory,iid)
    if not item: raise HTTPException(404,"Inventory item not found")
    if item.is_sample!=user.is_sample: raise HTTPException(404,"Inventory item not found")
    if item.organization_id==user.id: raise HTTPException(409,"You cannot report your own listing")
    if item.report_status=="Pending Review": raise HTTPException(409,"This listing is already reported")
    item.report_status="Pending Review"; item.report_reason=data.reason.strip(); item.reported_by_org_id=user.id; item.reviewed_by_org_id=None; item.reviewed_at=None; db.commit(); return {"reported":True,"status":item.report_status}

@app.patch("/api/admin/inventory-reports/{iid}")
def review_inventory_report(iid:int,data:InventoryReportReviewIn,db:Session=Depends(get_db),admin=Depends(roles("admin"))):
    if data.action not in ["Dismiss","Remove Listing"]: raise HTTPException(422,"Choose Dismiss or Remove Listing")
    item=db.get(Inventory,iid)
    if not item: raise HTTPException(404,"Inventory item not found")
    if item.report_status!="Pending Review": raise HTTPException(409,"Listing has no pending report")
    item.available=False if data.action=="Remove Listing" else item.available
    item.report_status="Removed" if data.action=="Remove Listing" else "Dismissed"; item.reviewed_by_org_id=admin.id; item.reviewed_at=datetime.now(timezone.utc)
    if data.notes.strip(): item.report_reason=(item.report_reason+"\nAdmin: "+data.notes.strip())[:2000]
    db.commit(); return inv_json(item)

@app.post("/api/admin/industrial-areas")
def add_industrial_area(data:IndustrialAreaIn,db:Session=Depends(get_db),admin=Depends(roles("admin"))):
    if db.scalar(select(IndustrialArea).where(func.lower(IndustrialArea.name)==data.name.lower().strip())): raise HTTPException(409,"Industrial area already exists")
    area=IndustrialArea(name=data.name.strip(),city=data.city.strip(),latitude=data.latitude,longitude=data.longitude,active=True); db.add(area); db.commit(); db.refresh(area)
    return {"id":area.id,"name":area.name,"city":area.city,"latitude":area.latitude,"longitude":area.longitude}
