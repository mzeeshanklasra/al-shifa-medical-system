"""Starter catalogue plan: ~1,000 realistic Pakistani medical-store products.

Brand/generic/company names are real, commonly stocked names. Every price is a
SETUP ESTIMATE only -- never claimed as current market/MRP price. The owner
must check and edit each price before real selling (SRS REQ-007/008).
"""
# brand, generic, category, form, strengths, companies, pack_units, unit, base_pack_price_rs, flags
# flags: R=prescription-required A=antibiotic C=controlled H=high-alert K=cold-chain
BASE = [
 ("Panadol","Paracetamol","Tablets","Tablet",["500mg","1000mg"],["GSK Pakistan"],100,"tablet",320,""),
 ("Panadol Extra","Paracetamol + Caffeine","Tablets","Tablet",["500mg/65mg"],["GSK Pakistan"],100,"tablet",450,""),
 ("Calpol","Paracetamol","Syrups & Suspensions","Syrup",["120mg/5ml"],["GSK Pakistan"],1,"bottle",180,""),
 ("Brufen","Ibuprofen","Tablets","Tablet",["200mg","400mg","600mg"],["Abbott Pakistan"],30,"tablet",285,""),
 ("Brufen","Ibuprofen","Syrups & Suspensions","Suspension",["100mg/5ml"],["Abbott Pakistan"],1,"bottle",210,""),
 ("Ponstan","Mefenamic Acid","Tablets","Tablet",["250mg","500mg"],["Pfizer Pakistan"],100,"tablet",620,"R"),
 ("Disprin","Aspirin","Tablets","Tablet",["300mg"],["Reckitt"],100,"tablet",180,""),
 ("Loprin","Aspirin","Tablets","Tablet",["75mg","150mg"],["Highnoon"],100,"tablet",150,""),
 ("Augmentin","Co-amoxiclav","Tablets","Tablet",["375mg","625mg","1000mg"],["GSK Pakistan"],6,"tablet",708,"RA"),
 ("Augmentin","Co-amoxiclav","Syrups & Suspensions","Suspension",["156mg/5ml","312mg/5ml"],["GSK Pakistan"],1,"bottle",420,"RA"),
 ("Amoxil","Amoxicillin","Capsules","Capsule",["250mg","500mg"],["GSK Pakistan"],100,"capsule",980,"RA"),
 ("Velosef","Cefradine","Capsules","Capsule",["250mg","500mg"],["GSK Pakistan"],12,"capsule",540,"RA"),
 ("Cefspan","Cefixime","Capsules","Capsule",["200mg","400mg"],["Sami"],5,"capsule",650,"RA"),
 ("Ciproxin","Ciprofloxacin","Tablets","Tablet",["250mg","500mg"],["Bayer Pakistan"],10,"tablet",720,"RA"),
 ("Flagyl","Metronidazole","Tablets","Tablet",["200mg","400mg"],["Sanofi Pakistan"],100,"tablet",540,"RA"),
 ("Flagyl","Metronidazole","Syrups & Suspensions","Suspension",["200mg/5ml"],["Sanofi Pakistan"],1,"bottle",230,"RA"),
 ("Azomax","Azithromycin","Tablets","Tablet",["250mg","500mg"],["Searle"],6,"tablet",780,"RA"),
 ("Klaricid","Clarithromycin","Tablets","Tablet",["250mg","500mg"],["Abbott Pakistan"],10,"tablet",1150,"RA"),
 ("Rigix","Cetirizine","Tablets","Tablet",["10mg"],["AGP"],10,"tablet",140,""),
 ("Softin","Loratadine","Tablets","Tablet",["10mg"],["AGP"],10,"tablet",220,""),
 ("Fexet","Fexofenadine","Tablets","Tablet",["60mg","120mg","180mg"],["Getz Pharma"],10,"tablet",380,""),
 ("Avil","Pheniramine","Tablets","Tablet",["25mg","50mg"],["Sanofi Pakistan"],100,"tablet",260,""),
 ("Arinac","Ibuprofen + Pseudoephedrine","Tablets","Tablet",["400mg/60mg"],["Abbott Pakistan"],100,"tablet",890,""),
 ("Arinac Forte","Ibuprofen + Pseudoephedrine","Tablets","Tablet",["600mg/60mg"],["Abbott Pakistan"],100,"tablet",1150,""),
 ("Hydryllin","Diphenhydramine + Ammonium Chloride","Syrups & Suspensions","Syrup",["14mg/5ml"],["Searle"],1,"bottle",190,""),
 ("Ventolin","Salbutamol","Inhalers","Inhaler",["100mcg"],["GSK Pakistan"],1,"inhaler",650,"R"),
 ("Ventolin","Salbutamol","Syrups & Suspensions","Syrup",["2mg/5ml"],["GSK Pakistan"],1,"bottle",170,"R"),
 ("Seretide","Fluticasone + Salmeterol","Inhalers","Inhaler",["25/125mcg","25/250mcg"],["GSK Pakistan"],1,"inhaler",2850,"R"),
 ("Montika","Montelukast","Tablets","Tablet",["4mg","5mg","10mg"],["Getz Pharma"],14,"tablet",840,"R"),
 ("Risek","Omeprazole","Capsules","Capsule",["20mg","40mg"],["Getz Pharma"],14,"capsule",560,"R"),
 ("Nexum","Esomeprazole","Tablets","Tablet",["20mg","40mg"],["AstraZeneca"],14,"tablet",980,"R"),
 ("Zantac","Ranitidine","Tablets","Tablet",["150mg","300mg"],["GSK Pakistan"],20,"tablet",320,""),
 ("Motilium","Domperidone","Tablets","Tablet",["10mg"],["Janssen"],30,"tablet",390,"R"),
 ("Gravinate","Dimenhydrinate","Tablets","Tablet",["50mg"],["Searle"],100,"tablet",480,""),
 ("Imodium","Loperamide","Capsules","Capsule",["2mg"],["Janssen"],10,"capsule",260,""),
 ("ORS","Oral Rehydration Salts","Sachets","Sachet",["20.5g"],["WHO Formula"],1,"sachet",60,""),
 ("Smecta","Diosmectite","Sachets","Sachet",["3g"],["Ipsen"],10,"sachet",720,""),
 ("Duphalac","Lactulose","Syrups & Suspensions","Syrup",["3.35g/5ml"],["Abbott Pakistan"],1,"bottle",520,""),
 ("Cremaffin","Liquid Paraffin + Milk of Magnesia","Syrups & Suspensions","Suspension",["170ml"],["Abbott Pakistan"],1,"bottle",340,""),
 ("Getryl","Glimepiride","Tablets","Tablet",["1mg","2mg","3mg","4mg"],["Getz Pharma"],20,"tablet",420,"R"),
 ("Neodipar","Metformin","Tablets","Tablet",["500mg","850mg"],["Sami"],50,"tablet",380,"R"),
 ("Glucophage","Metformin","Tablets","Tablet",["500mg","850mg","1000mg"],["Merck Pakistan"],50,"tablet",460,"R"),
 ("Janumet","Sitagliptin + Metformin","Tablets","Tablet",["50/500mg","50/1000mg"],["MSD Pakistan"],14,"tablet",1650,"R"),
 ("Insulin Mixtard","Insulin Human 30/70","Injections","Injection",["100IU/ml"],["Novo Nordisk"],1,"vial",1450,"RK"),
 ("Insulin Actrapid","Insulin Human Regular","Injections","Injection",["100IU/ml"],["Novo Nordisk"],1,"vial",1380,"RK"),
 ("Eziday","Losartan","Tablets","Tablet",["50mg","100mg"],["Searle"],20,"tablet",620,"R"),
 ("Co-Diovan","Valsartan + Hydrochlorothiazide","Tablets","Tablet",["80/12.5mg","160/12.5mg"],["Novartis Pakistan"],14,"tablet",1180,"R"),
 ("Norvasc","Amlodipine","Tablets","Tablet",["5mg","10mg"],["Pfizer Pakistan"],30,"tablet",540,"R"),
 ("Cardilol","Carvedilol","Tablets","Tablet",["6.25mg","12.5mg","25mg"],["Searle"],20,"tablet",480,"R"),
 ("Concor","Bisoprolol","Tablets","Tablet",["2.5mg","5mg","10mg"],["Merck Pakistan"],30,"tablet",620,"R"),
 ("Lasix","Furosemide","Tablets","Tablet",["40mg"],["Sanofi Pakistan"],100,"tablet",420,"R"),
 ("Aldactone","Spironolactone","Tablets","Tablet",["25mg","100mg"],["Searle"],30,"tablet",780,"R"),
 ("Lipiget","Atorvastatin","Tablets","Tablet",["10mg","20mg","40mg"],["Getz Pharma"],10,"tablet",520,"R"),
 ("Crestor","Rosuvastatin","Tablets","Tablet",["5mg","10mg","20mg"],["AstraZeneca"],14,"tablet",1240,"R"),
 ("Plavix","Clopidogrel","Tablets","Tablet",["75mg"],["Sanofi Pakistan"],14,"tablet",980,"R"),
 ("Angised","Glyceryl Trinitrate","Tablets","Tablet",["0.5mg"],["GSK Pakistan"],30,"tablet",340,"RH"),
 ("Surbex-Z","Multivitamin + Zinc","Tablets","Tablet",["Zinc 22.5mg"],["Abbott Pakistan"],30,"tablet",890,""),
 ("CaC-1000 Plus","Calcium + Vitamins","Tablets","Effervescent Tablet",["1000mg"],["GSK Pakistan"],10,"tablet",720,""),
 ("Osnate-D","Calcium + Vitamin D3","Tablets","Tablet",["600mg/400IU"],["Searle"],30,"tablet",640,""),
 ("Fefol","Ferrous Sulphate + Folic Acid","Capsules","Capsule",["150mg/0.5mg"],["GSK Pakistan"],30,"capsule",420,""),
 ("Sangobion","Iron + Vitamins","Capsules","Capsule",["250mg"],["Merck Pakistan"],28,"capsule",760,""),
 ("Neurobion","Vitamin B1+B6+B12","Tablets","Tablet",["100/200/200"],["Merck Pakistan"],20,"tablet",580,""),
 ("Methycobal","Mecobalamin","Tablets","Tablet",["500mcg"],["Eisai"],30,"tablet",690,"R"),
 ("Deltacortril","Prednisolone","Tablets","Tablet",["5mg"],["Pfizer Pakistan"],100,"tablet",520,"RH"),
 ("Decadron","Dexamethasone","Tablets","Tablet",["0.5mg"],["MSD Pakistan"],100,"tablet",380,"RH"),
 ("Betnelan","Betamethasone","Tablets","Tablet",["0.5mg"],["GSK Pakistan"],100,"tablet",340,"RH"),
 ("Thyroxine","Levothyroxine","Tablets","Tablet",["50mcg","100mcg"],["GSK Pakistan"],100,"tablet",460,"R"),
 ("Neo-Mercazole","Carbimazole","Tablets","Tablet",["5mg"],["Abbott Pakistan"],100,"tablet",720,"R"),
 ("Cipralex","Escitalopram","Tablets","Tablet",["5mg","10mg","20mg"],["Lundbeck"],14,"tablet",980,"R"),
 ("Prozac","Fluoxetine","Capsules","Capsule",["20mg"],["Eli Lilly"],14,"capsule",840,"R"),
 ("Rivotril","Clonazepam","Tablets","Tablet",["0.5mg","2mg"],["Roche Pakistan"],30,"tablet",620,"RC"),
 ("Lexotanil","Bromazepam","Tablets","Tablet",["3mg","6mg"],["Roche Pakistan"],30,"tablet",540,"RC"),
 ("Valium","Diazepam","Tablets","Tablet",["2mg","5mg","10mg"],["Roche Pakistan"],50,"tablet",480,"RC"),
 ("Xanax","Alprazolam","Tablets","Tablet",["0.25mg","0.5mg","1mg"],["Pfizer Pakistan"],30,"tablet",580,"RC"),
 ("Tramal","Tramadol","Capsules","Capsule",["50mg"],["Searle"],20,"capsule",660,"RC"),
 ("Nuberol Forte","Paracetamol + Orphenadrine","Tablets","Tablet",["650mg/50mg"],["Searle"],100,"tablet",980,"R"),
 ("Voltral","Diclofenac Sodium","Tablets","Tablet",["50mg","100mg"],["Novartis Pakistan"],20,"tablet",420,"R"),
 ("Voltral Emulgel","Diclofenac Gel","Creams/Gels/Ointments","Gel",["1% 20g","1% 50g"],["Novartis Pakistan"],1,"tube",380,""),
 ("Fastum Gel","Ketoprofen Gel","Creams/Gels/Ointments","Gel",["2.5% 30g"],["Menarini"],1,"tube",460,""),
 ("Polyfax","Polymyxin B + Bacitracin","Creams/Gels/Ointments","Ointment",["20g"],["GSK Pakistan"],1,"tube",240,""),
 ("Betnovate","Betamethasone Valerate","Creams/Gels/Ointments","Cream",["0.1% 15g"],["GSK Pakistan"],1,"tube",210,"R"),
 ("Fucidin","Fusidic Acid","Creams/Gels/Ointments","Cream",["2% 15g"],["Leo Pharma"],1,"tube",520,"RA"),
 ("Canesten","Clotrimazole","Creams/Gels/Ointments","Cream",["1% 20g"],["Bayer Pakistan"],1,"tube",340,""),
 ("Daktarin","Miconazole","Creams/Gels/Ointments","Gel",["2% 15g"],["Janssen"],1,"tube",310,""),
 ("Burnol","Aminacrine + Cetrimide","Creams/Gels/Ointments","Cream",["25g"],["Reckitt"],1,"tube",180,""),
 ("Betadine","Povidone Iodine","Creams/Gels/Ointments","Solution",["10% 60ml"],["Mundipharma"],1,"bottle",260,""),
 ("Sofra-Tulle","Framycetin Gauze","Surgical Supplies","Dressing",["10cm x 10cm"],["Sanofi Pakistan"],10,"piece",480,""),
 ("Cotton Wool","Absorbent Cotton","Surgical Supplies","Pack",["100g","400g"],["Local Surgical"],1,"pack",220,""),
 ("Crepe Bandage","Elastic Bandage","Surgical Supplies","Bandage",["7.5cm","10cm"],["Local Surgical"],1,"piece",180,""),
 ("Surgical Gloves","Latex Examination Gloves","Surgical Supplies","Gloves",["Medium","Large"],["Local Surgical"],100,"pair",950,""),
 ("Disposable Syringe","Sterile Syringe","Surgical Supplies","Syringe",["3ml","5ml","10ml"],["BD Pakistan"],100,"piece",1450,""),
 ("IV Cannula","IV Cannula","Surgical Supplies","Cannula",["20G","22G","24G"],["BD Pakistan"],50,"piece",3200,""),
 ("Normal Saline","Sodium Chloride 0.9%","IV Fluids","Infusion",["500ml","1000ml"],["Searle"],1,"bottle",180,"R"),
 ("Ringer Lactate","Ringer Lactate Solution","IV Fluids","Infusion",["500ml","1000ml"],["Searle"],1,"bottle",210,"R"),
 ("Dextrose 5%","Dextrose Solution","IV Fluids","Infusion",["500ml","1000ml"],["Searle"],1,"bottle",195,"R"),
 ("Inj. Augmentin","Co-amoxiclav Injection","Injections","Injection",["600mg","1.2g"],["GSK Pakistan"],1,"vial",420,"RA"),
 ("Inj. Rocephin","Ceftriaxone","Injections","Injection",["250mg","500mg","1000mg"],["Roche Pakistan"],1,"vial",680,"RA"),
 ("Inj. Voltral","Diclofenac Injection","Injections","Injection",["75mg/3ml"],["Novartis Pakistan"],5,"ampoule",390,"R"),
 ("Inj. Gravinate","Dimenhydrinate Injection","Injections","Injection",["50mg/ml"],["Searle"],5,"ampoule",340,"R"),
 ("Inj. Lasix","Furosemide Injection","Injections","Injection",["20mg/2ml"],["Sanofi Pakistan"],5,"ampoule",310,"R"),
 ("Inj. Avil","Pheniramine Injection","Injections","Injection",["45.5mg/2ml"],["Sanofi Pakistan"],5,"ampoule",360,"R"),
 ("Inj. Decadron","Dexamethasone Injection","Injections","Injection",["4mg/ml"],["MSD Pakistan"],1,"vial",190,"RH"),
 ("Inj. Neurobion","Vitamin B Complex Injection","Injections","Injection",["3ml"],["Merck Pakistan"],3,"ampoule",520,""),
 ("Betnesol Eye Drops","Betamethasone Eye Drops","Drops","Eye Drops",["0.1% 5ml"],["GSK Pakistan"],1,"bottle",210,"R"),
 ("Tobradex","Tobramycin + Dexamethasone","Drops","Eye Drops",["5ml"],["Alcon"],1,"bottle",540,"RA"),
 ("Ciloxan","Ciprofloxacin Eye Drops","Drops","Eye Drops",["0.3% 5ml"],["Alcon"],1,"bottle",380,"RA"),
 ("Xalatan","Latanoprost Eye Drops","Drops","Eye Drops",["0.005% 2.5ml"],["Pfizer Pakistan"],1,"bottle",1850,"RK"),
 ("Otrivin","Xylometazoline Nasal Drops","Drops","Nasal Drops",["0.05%","0.1%"],["GSK Pakistan"],1,"bottle",190,""),
 ("Iliadin","Oxymetazoline Nasal Drops","Drops","Nasal Drops",["0.025%","0.05%"],["Merck Pakistan"],1,"bottle",210,""),
 ("Ear Wax Drops","Wax Softener Drops","Drops","Ear Drops",["10ml"],["Local Pharma"],1,"bottle",170,""),
 ("Pampers","Baby Diapers","Baby Care","Diapers",["Small 24s","Medium 24s","Large 20s"],["P&G Pakistan"],1,"pack",1450,""),
 ("Johnson Baby Soap","Baby Soap","Baby Care","Soap",["100g"],["Johnson & Johnson"],1,"piece",220,""),
 ("Lactogen","Infant Formula","Baby Care","Formula",["Stage 1 400g","Stage 2 400g"],["Nestle Pakistan"],1,"tin",1650,""),
 ("Cerelac","Infant Cereal","Baby Care","Cereal",["Wheat 350g"],["Nestle Pakistan"],1,"pack",780,""),
 ("Digital Thermometer","Digital Thermometer","Equipment","Device",["Flexible Tip"],["Omron"],1,"piece",850,""),
 ("BP Apparatus","Digital Blood Pressure Monitor","Equipment","Device",["Arm Type"],["Omron"],1,"piece",6850,""),
 ("Glucometer","Blood Glucose Meter","Equipment","Device",["With 10 Strips"],["Accu-Chek"],1,"piece",3450,""),
 ("Glucose Strips","Blood Glucose Test Strips","Equipment","Strips",["25s","50s"],["Accu-Chek"],1,"pack",2250,""),
 ("Nebulizer","Compressor Nebulizer","Equipment","Device",["Home Use"],["Omron"],1,"piece",7850,""),
 ("Pulse Oximeter","Fingertip Pulse Oximeter","Equipment","Device",["LED Display"],["Local Medical"],1,"piece",2850,""),
 ("Face Mask","Surgical Face Mask","Personal Care","Mask",["50s"],["Local Surgical"],50,"piece",450,""),
 ("Hand Sanitizer","Alcohol Hand Sanitizer","Personal Care","Gel",["100ml","500ml"],["Local Pharma"],1,"bottle",240,""),
 ("Dettol","Antiseptic Liquid","Personal Care","Solution",["125ml","250ml"],["Reckitt"],1,"bottle",320,""),
 ("Ensure","Nutritional Supplement","Nutritional Products","Powder",["400g Vanilla"],["Abbott Pakistan"],1,"tin",2850,""),
 ("Pediasure","Kids Nutritional Supplement","Nutritional Products","Powder",["400g"],["Abbott Pakistan"],1,"tin",2650,""),
 ("Glucerna","Diabetic Nutritional Supplement","Nutritional Products","Powder",["400g"],["Abbott Pakistan"],1,"tin",3250,""),
 ("Zincat","Zinc Sulphate","Syrups & Suspensions","Syrup",["20mg/5ml"],["AGP"],1,"bottle",210,""),
 ("Kaltin","Kaolin + Pectin","Syrups & Suspensions","Suspension",["120ml"],["Abbott Pakistan"],1,"bottle",240,""),
 ("Entamizole","Diloxanide + Metronidazole","Tablets","Tablet",["250/200mg"],["Abbott Pakistan"],30,"tablet",520,"RA"),
 ("Vermox","Mebendazole","Tablets","Tablet",["100mg"],["Janssen"],6,"tablet",280,""),
 ("Zentel","Albendazole","Tablets","Tablet",["200mg"],["GSK Pakistan"],2,"tablet",190,""),
 ("Duphaston","Dydrogesterone","Tablets","Tablet",["10mg"],["Abbott Pakistan"],20,"tablet",1450,"R"),
 ("Primolut-N","Norethisterone","Tablets","Tablet",["5mg"],["Bayer Pakistan"],30,"tablet",620,"R"),
 ("Loette","Levonorgestrel + Ethinylestradiol","Tablets","Tablet",["21s"],["Pfizer Pakistan"],21,"tablet",480,"R"),
 ("Viagra","Sildenafil","Tablets","Tablet",["50mg","100mg"],["Pfizer Pakistan"],4,"tablet",1850,"R"),
 ("Tamsolin","Tamsulosin","Capsules","Capsule",["0.4mg"],["Getz Pharma"],20,"capsule",720,"R"),
 ("Finasteride","Finasteride","Tablets","Tablet",["1mg","5mg"],["Getz Pharma","Sami","Hilton"],30,"tablet",680,"R"),
]
GENERIC_COMPANIES = ["Getz Pharma","Sami","Hilton","Searle","AGP","Martin Dow","Ferozsons","PharmEvo","Indus","Bosch","Highnoon","Adamjee"]
SYNONYMS = {
 "paracetamol":"bukhar fever dard pain","ibuprofen":"dard pain sozish","cetirizine":"allergy chheenk",
 "omeprazole":"tezab acidity gas","metformin":"sugar diabetes","amlodipine":"bp blood pressure",
 "salbutamol":"dama asthma saans","co-amoxiclav":"antibiotic infection","metronidazole":"pait dast amoeba",
 "loperamide":"dast diarrhea","oral rehydration salts":"ors namak pani dast","insulin human 30/70":"sugar insulin",
}
def _barcode(n):
    base = f"896{n:09d}"[:12]
    s = sum((int(c)* (3 if i%2 else 1)) for i,c in enumerate(base))
    return base + str((10 - s % 10) % 10)

def generate_catalogue(target=1042):
    """Round-robin variants so every category is represented before the cap."""
    variants = []
    for bi, b in enumerate(BASE):
        brand, generic, cat, form, strengths, companies, pack_units, unit, price, flags = b
        vs = []
        for si, st in enumerate(strengths):
            for ci, comp in enumerate(companies + [c for c in GENERIC_COMPANIES if c not in companies][:4]):
                for pi, mult in enumerate([1, 2] if pack_units >= 10 else [1]):
                    vs.append((si, st, ci, comp, pi, mult))
        vs.sort(key=lambda v: (v[2] > 0, v[4], v[0], v[2]))
        variants.append(vs)
    out, seen, round_i = [], set(), 0
    while len(out) < target:
        progressed = False
        for bi, b in enumerate(BASE):
            if len(out) >= target: break
            if round_i >= len(variants[bi]): continue
            progressed = True
            brand, generic, cat, form, strengths, companies, pack_units, unit, price, flags = b
            si, st, ci, comp, pi, mult = variants[bi][round_i]
            generic_label = ci >= len(companies)
            name = f"{generic} {st} {form}" if generic_label else f"{brand} {st} {form}"
            units = pack_units * mult
            key = (name.lower(), comp.lower(), units)
            if key in seen: continue
            seen.add(key)
            strength_factor = 1 + 0.35 * si
            company_factor = 1.0 if ci == 0 else (0.82 + 0.04 * (ci % 4))
            sale_pack = round(price * strength_factor * company_factor * (mult if mult == 1 else 1.9), 2)
            purchase_pack = round(sale_pack * 0.78, 2)
            n = len(out) + 1
            out.append({
                "code": f"MED-{n:04d}", "brand": name, "generic": generic, "strength": st,
                "form": form, "category": cat, "company": comp,
                "pack_size": f"{units} {unit}s" if units > 1 else f"1 {unit}",
                "units_per_pack": units, "unit_type": unit, "barcode": _barcode(n),
                "purchase_price": purchase_pack, "sale_price": sale_pack,
                "min_stock": 20 if unit in ("tablet","capsule") else 5,
                "storage": "2-8C fridge" if "K" in flags else "Room temperature, dry place",
                "cold_chain": 1 if "K" in flags else 0,
                "rx_required": 1 if "R" in flags else 0,
                "schedule": "controlled" if "C" in flags else ("antibiotic" if "A" in flags else ("prescription-only" if "R" in flags else "ordinary")),
                "high_alert": 1 if "H" in flags else 0,
                "rack": f"{cat[:1].upper()}-{(bi % 12)+1}",
                "synonyms": SYNONYMS.get(generic.lower(), ""),
                "price_note": "setup estimate - edit before selling",
            })
        round_i += 1
        if not progressed: break
    return out
