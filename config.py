# config.py - the only file you normally need to edit.
# Sources, channel usernames, cities, field keywords and filters all live here.

# ---------------------------------------------------------------------------
# 1. SOURCE CHANNELS (public Telegram job channels, handle without the @)
#    Tier 1 is read first, so its version of a job wins when several channels
#    post the same job. If a handle is wrong or has no web preview, the run
#    log will say "no posts found" for it.
# ---------------------------------------------------------------------------
SOURCES = [
    (1, "freelance_ethio"),      # Afriwork
    (1, "ethiojobsofficial"),    # Ethiojobs
    (1, "ethreporterjobs"),      # Ethiopian Reporter Jobs
    (1, "geezjobs_ethiopia"),    # GeezJobs
    (1, "etcareersjobs"),        # Etcareers.com
    (2, "Ethiojobs2000"),        # Ethio Jobs Vacancy
    (2, "ethio_job_vacancy1"),   # Ethio Job Vacancy
    (2, "Ethiojobshubs"),        # Ethio Jobs Hub
    (2, "vacancyforallethio"),   # Vacancy For All
    (2, "sera7"),                # Ethiopian vacancy
    (2, "Ethiojob1Vacancy"),     # Ethio Job Vacancy
    (3, "vacancy3"),             # NGO jobs + Vacancy
    (3, "ngojobethiopia"),       # NGO jobs Ethiopia
    (3, "ngovacancy"),           # NGO vacancy in Ethiopia
    (3, "josad_software"),       # Josad Software Jobs
    # (3, "ethio_software_jobs"),  # no web preview, returned nothing; add back if it ever works
    (3, "michujobs"),            # Michu Jobs
    (3, "melat_nigussie_16"),    # added by the owner (check the first dry run shows posts)
]

# Channels whose posts lean towards one of your field channels.
SOURCE_HINTS = {"ngojobethiopia": "health", "ngovacancy": "health"}
# Channels that post ONLY NGO/UN jobs: everything from them goes to Health & NGO
SOURCE_NGO = ["ngojobethiopia", "ngovacancy"]

# A job needs at least this score to be sorted (1 = any keyword hit, 2 = stricter)
MIN_SCORE = 1

# ---------------------------------------------------------------------------
# 2. YOUR FIELD CHANNELS (public usernames, with the @)
# ---------------------------------------------------------------------------
CHANNELS = {
    "business": "@buiwork_business",
    "tech": "@buiwork_tech",
    "skilled": "@buiwork_skilled",
    "health": "@buiwork_health",
}

# ---------------------------------------------------------------------------
# 3. LIMITS
# ---------------------------------------------------------------------------
MAX_AGE_DAYS = 14          # ignore posts older than this
MAX_POSTS_PER_RUN = 40     # safety cap per run (leftovers wait for the next run)
MIN_TEXT_LEN = 100         # shorter posts are not job ads
SECONDS_BETWEEN_POSTS = 3.5
SILENT_ALERT_HOURS = 24    # warn the admin when a source returns nothing this long

# ---------------------------------------------------------------------------
# 4. CITIES -> (display name, hashtag). First match wins.
# ---------------------------------------------------------------------------
CITIES = [
    ("Addis Ababa", "AddisAbaba", ["addis ababa", "addis abeba", "addis", "bole", "kazanchis", "kirkos",
                                    "arada", "lideta", "yeka", "nifas silk", "kolfe", "akaki", "gulele",
                                    "addis ketema", "piassa", "megenagna", "cmc", "gerji", "ayat", "lebu"]),
    ("Adama", "Adama", ["adama", "nazret", "nazareth"]),
    ("Hawassa", "Hawassa", ["hawassa", "awassa"]),
    ("Bahir Dar", "BahirDar", ["bahir dar", "bahirdar"]),
    ("Mekelle", "Mekelle", ["mekelle", "mekele"]),
    ("Dire Dawa", "DireDawa", ["dire dawa", "diredawa"]),
    ("Gondar", "Gondar", ["gondar", "gonder"]),
    ("Jimma", "Jimma", ["jimma"]),
]
OTHER_TOWNS = ["Dukem", "Burayu", "Sululta", "Sebeta", "Bishoftu", "Debre Zeit", "Dessie", "Debre Markos",
               "Debre Birhan", "Shashemene", "Arba Minch", "Jijiga", "Semera", "Gambela", "Assosa", "Harar",
               "Woldia", "Nekemte", "Ambo", "Welkite", "Hosaena", "Dilla", "Shire", "Axum", "Adigrat",
               "Kombolcha", "Gelan", "Legetafo", "Mojo", "Modjo", "Koka", "Wolaita Sodo", "Sodo", "Bale",
               "Robe", "Mizan", "Metu", "Gimbi", "Dembi Dolo", "Kebri Dehar", "Sheger"]

# Jobs that mention one of these places and no Ethiopian city are dropped.
FOREIGN = (r"\b(dubai|saudi|riyadh|jeddah|qatar|doha|kuwait|oman|bahrain|lebanon|beirut|uae|abu dhabi|"
           r"nairobi|kenya|uganda|kampala|rwanda|kigali|tanzania|dar es salaam|south sudan|juba|somalia|"
           r"mogadishu|djibouti|nigeria|abroad|overseas|remote only|work from home worldwide)\b")

# ---------------------------------------------------------------------------
# 5. SCAM PATTERNS (a match is ignored when the same sentence says no/free)
# ---------------------------------------------------------------------------
SCAM = [r"registration fee", r"application fee", r"processing fee", r"admin(istration)? fee", r"pay (a|the) fee",
        r"send (us )?money", r"deposit (is )?required", r"guaranteed (job|visa)", r"visa sponsorship fee",
        r"earn \$?\d+ ?(usd|dollars)? (per|a) (day|week)", r"whatsapp only", r"no (cv|experience) required.{0,40}"
        r"(earn|salary)"]
SCAM_NEGATION = r"(does not|do not|doesn't|don't|never|no|free of charge|without|not charge|not ask)"

# ---------------------------------------------------------------------------
# 6. NGO / UN employers -> always go to the Health & NGO channel
# ---------------------------------------------------------------------------
NGO_PHRASES = [r"non[- ]?governmental", r"non-?profit", r"terms of reference", r"\btor\b", r"coopi",
               r"cooperazione internazionale", r"samaritan", r"hanns r\.? neumann", r"\bhrns\b", r"cheshire", r"\b(international|local|national) ngo\b", r"united nations", r"\bun agency\b",
               r"unhcr", r"unicef", r"\bwfp\b", r"world food programme", r"undp", r"unfpa", r"unesco", r"unops",
               r"\bocha\b", r"usaid", r"\bfao\b", r"\biom\b", r"refugee council", r"save the children",
               r"world vision", r"oxfam", r"mercy corps", r"plan international", r"international rescue committee",
               r"concern worldwide", r"helvetas", r"christian aid", r"action against hunger", r"red cross",
               r"catholic relief", r"cordaid", r"care international", r"care ethiopia", r"medecins", r"\bmsf\b",
               r"amref", r"fhi ?360", r"jhpiego", r"pathfinder", r"intrahealth", r"world health organization",
               r"technoserve", r"\bgiz\b", r"\bjica\b", r"world bank", r"african union", r"\bunep\b",
               r"\bunwomen\b", r"\bipas\b", r"\bpact\b ethiopia", r"clinton health", r"\bcdc\b", r"\bifrc\b",
               r"\bicrc\b"]
# Hashtags (underscores removed, lowercase) that mark an NGO or UN job
NGO_TAGS = ["ngo", "ngos", "ngojobs", "ngojob", "un", "unjobs", "undpjobs", "unicefjobs", "unhcrjobs",
            "humanitarianjobs", "ngovacancy"]
UN_PHRASES = [r"united nations", r"unhcr", r"unicef", r"\bwfp\b", r"undp", r"unfpa", r"unesco", r"unops", r"\bocha\b",
              r"\bfao\b", r"\biom\b", r"\bunep\b", r"world health organization"]

# ---------------------------------------------------------------------------
# 7. FIELD KEYWORDS: (sub-field hashtag, channel, [keywords])
#    A keyword matches the START of a word (so "accountant" also matches
#    "accountants"). Matches in the title count 3, in the body 1 (max 3).
#    Order matters on ties: earlier entries win.
# ---------------------------------------------------------------------------
FIELDS = [
    # ---- Health & NGO
    ("Doctor", "health", ["doctor", "physician", "medical doctor", "general practitioner", "surgeon", "gynecolog",
                           "pediatric", "dentist", "radiolog", "anesthes", "anaesthes", "psychiatr"]),
    ("Nurse", "health", ["nurse", "nursing"]),
    ("Midwife", "health", ["midwi"]),
    ("Pharmacy", "health", ["pharmac", "druggist"]),
    ("Laboratory", "health", ["laborator", "lab technician", "lab technologist", "medical lab"]),
    ("PublicHealth", "health", ["public health", "health officer", "epidemiolog", "hiv", "nutrition", "wash ",
                                "sanitation", "hygiene", "community health", "health extension", "immunization",
                                "malaria", "clinic", "hospital", "health center", "health centre", "medical"]),
    ("Program", "health", ["program officer", "programme officer", "project officer", "program manager",
                           "programme manager", "project manager", "program coordinator", "project coordinator",
                           "program assistant", "programme assistant", "project assistant", "program director"]),
    ("MEAL", "health", ["monitoring and evaluation", "m&e", "meal officer", "meal "]),
    ("Humanitarian", "health", ["humanitarian", "protection officer", "case worker", "refugee", "livelihood",
                                "cash transfer", "emergency response", "camp coordination"]),
    # ---- Technical & Professional
    ("ICT", "tech", ["ict", "it support", "it officer", "it specialist", "it expert", "system administrator",
                     "sysadmin", "help desk", "database administrator", "network administrator",
                     "information technology", "computer science"]),
    ("Software", "tech", ["software", "developer", "programmer", "full stack", "fullstack", "front end", "frontend",
                          "back end", "backend", "mobile app", "android", "web developer", "devops", "qa engineer",
                          "tester", "data engineer", "data scientist", "machine learning", "python", "php",
                          "react", "node.js", "flutter", "laravel"]),
    ("Networking", "tech", ["network engineer", "cisco", "telecom", "fiber", "fibre", "radio engineer"]),
    ("Civil", "tech", ["civil engineer", "structural", "site engineer", "road engineer", "quantity surveyor",
                       "land surveyor", "survey engineer", "highway", "water engineer", "construction engineer",
                       "geotechnical", "hydrolog"]),
    ("Electrical", "tech", ["electrical engineer", "electromechanical", "electronics", "power engineer", "solar",
                            "substation", "scada", "instrumentation"]),
    ("Mechanical", "tech", ["mechanical engineer", "industrial engineer", "mechatronic", "hvac",
                            "biomedical engineer", "production engineer", "maintenance engineer",
                            "chemical engineer", "process engineer"]),
    ("Engineering", "tech", ["engineer", "engineering"]),
    ("Architecture", "tech", ["architect", "interior design", "urban planning", "landscape"]),
    ("Design", "tech", ["graphic design", "ui/ux", "ux designer", "ui designer", "designer", "illustrator",
                        "animator", "motion graphic"]),
    ("Teaching", "tech", ["teacher", "lecturer", "instructor", "professor", "tutor", "trainer", "assistant lecturer",
                          "principal", "kindergarten", "educator", "teaching"]),
    ("Translation", "tech", ["translator", "interpreter", "translation", "transcription"]),
    ("Research", "tech", ["researcher", "research assistant", "research officer", "research fellow", "data analyst",
                          "statistician", "enumerator", "data collector"]),
    ("Media", "tech", ["journalist", "reporter", "editor", "producer", "camera", "videographer", "photographer",
                       "presenter", "content creator", "broadcast", "radio"]),
    # ---- Manufacturing & Skilled
    ("Textile", "skilled", ["textile", "spinning", "weaving", "knitting", "dyeing", "fabric"]),
    ("Garment", "skilled", ["garment", "apparel", "cutting operator", "pattern maker", "ironing", "finishing operator"]),
    ("SewingOperator", "skilled", ["sewing machine operator", "sewing", "tailor", "sewer", "embroider"]),
    ("Production", "skilled", ["production", "factory", "line operator", "plant operator",
                               "packing", "packer", "assembly", "quality controller", "quality inspector",
                               "operator", "shift supervisor", "foreman", "welder", "fabricat", "cnc", "lathe"]),
    ("Construction", "skilled", ["construction", "mason", "carpenter", "plumber", "painter", "steel fixer",
                                 "bar bender", "site foreman", "tiler", "scaffold", "heavy equipment", "excavator",
                                 "bulldozer", "crane operator", "road worker"]),
    ("Technician", "skilled", ["technician"]),
    ("Mechanic", "skilled", ["mechanic", "auto electrician", "auto body", "vehicle maintenance", "garage"]),
    ("Driver", "skilled", ["driver", "chauffeur", "motorcycle rider", "delivery rider", "courier"]),
    ("Security", "skilled", ["security guard", "security officer", "guard", "security head", "security supervisor",
                             "security manager", "watchman", "police training"]),
    ("Hospitality", "skilled", ["waiter", "waitress", "cook", "chef", "barista", "bartender", "housekeeping", "hotel",
                                "restaurant", "kitchen", "spa ", "steward", "cafeteria", "catering",
                                "food and beverage"]),
    ("Cleaning", "skilled", ["cleaner", "janitor", "cleaning", "housemaid", "laundry", "gardener"]),
    ("Warehouse", "skilled", ["storekeeper", "store keeper", "warehouse", "loader", "forklift", "store clerk",
                              "inventory clerk"]),
    ("GeneralWorker", "skilled", ["daily laborer", "daily labourer", "general worker", "helper", "laborer",
                                  "labourer", "porter", "messenger", "office boy", "handyman",
                                  "low and medium skilled"]),
    ("Agriculture", "skilled", ["agronom", "agricultur", "veterinar", "livestock", "poultry", "farm", "horticultur",
                                "crop", "forestry", "irrigation", "animal feed", "dairy"]),
    # ---- Business & Management
    ("Accounting", "business", ["accountant", "accounting", "bookkeep", "auditor", "audit", "cashier", "tax ",
                                "payroll", "budget officer", "accounts"]),
    ("Finance", "business", ["finance", "treasury", "financial analyst", "credit analyst", "loan officer",
                             "investment", "microfinance", "insurance", "underwriter", "actuar", "claims"]),
    ("Banking", "business", ["bank", "teller", "banking", "relationship manager"]),
    ("HR", "business", ["human resource", "human capital", "hr ", "recruitment", "recruiter", "talent", "personnel"]),
    ("Admin", "business", ["administrat", "admin ", "office manager", "executive assistant", "personal assistant",
                           "office assistant", "data entry", "clerk"]),
    ("Secretary", "business", ["secretary", "secretarial", "receptionist", "reception", "front desk", "typist"]),
    ("Sales", "business", ["sales", "salesperson", "salesman", "merchandis", "account executive",
                           "business development", "telesales", "retail"]),
    ("Marketing", "business", ["marketing", "brand", "public relations", "communications", "communication officer",
                               "advertis", "copywriter", "community manager", "social media", "content"]),
    ("Procurement", "business", ["procurement", "purchas", "supply chain", "buyer", "sourcing", "tender"]),
    ("Logistics", "business", ["logistic", "distribution", "transport officer", "fleet", "dispatcher", "freight",
                               "shipping", "customs clearance", "import export"]),
    ("CustomerService", "business", ["customer service", "customer care", "call center", "call centre",
                                     "client service", "customer support"]),
    ("Legal", "business", ["lawyer", "attorney", "legal", "paralegal", "llb", "advocate", "prosecutor",
                           "compliance"]),
    ("Management", "business", ["manager", "director", "head of", "chief", "ceo", "coo", "cfo", "team leader",
                                "general manager", "supervisor"]),
]

# Hashtags that source channels already attach (underscores = spaces) -> channel.
HASHTAG_HINTS = {
    "health": ["health_care", "nursing", "environmental_health", "medical", "pharmacy", "public_health", "medicine",
               "health", "midwifery", "laboratory", "clinical"],
    "tech": ["ict", "engineering", "computer_science_and_information_technology", "electromechanical_engineering",
             "mechanical_engineering", "civil_engineering", "electrical_engineering", "software_engineering",
             "teaching", "education", "architecture", "information_technology", "telecommunication", "design"],
    "skilled": ["low_and_medium_skilled_worker", "auto_mechanical_skilled_worker", "skilled_worker", "security",
                "hospitality", "hotel", "driver", "construction", "manufacturing", "tourism"],
    "business": ["business", "business_management", "secretarial_admin_and_clerical", "accounting", "finance",
                 "banking", "human_resource", "sales", "marketing", "management", "law", "procurement",
                 "logistics", "economics"],
}


# ---------------------------------------------------------------------------
# 8. CLEANING: lines that are promotion for the source channel are removed from the reposted quote
# ---------------------------------------------------------------------------
PROMO_PATTERNS = [
    r"t\.me/joinchat", r"t\.me/\+", r"telegram\.me/joinchat",
    r"join (us|our) (on |at )?(channel|group|telegram)", r"^\W*join\b.*@\w+", r"subscribe",
    r"share (this|to|with)\b", r"don.t forget to share", r"\u12eb\u130b\u1229",          # Amharic "share"
    r"browse \d+\+? job", r"^\W*from\s*:.*(@|\.com|\.net|\.org)", r"^\W*_{2,}\W*$", r"^[\s=\-]{3,}$", r"^\W*private client\W*$",
    r"^\W*\d+ jobs? posted\W*$", r"^\W*website link\b", r"@geezalert_bot", r"telegram \u120b\u12ed",
    r"advertis", r"^\W*(https?://)?(fb\.me|facebook\.com)/\S+\W*$",
    r"^\W*@\w+(\s*[|]\s*\S+)*\W*$",          # a line that is only @handles
]
# Lines dropped only from the reposted quote (still used for sorting)
DISPLAY_ONLY_DROP = [r"^\W*related jobs\s*:"]
# Everything from the first line matching this onwards is cut (navigation blocks)
FOOTER_CUT = r"explore more jobs"

# Posts with more than this share of Amharic letters are skipped (network is English-only)
AMHARIC_MAX_RATIO = 0.3

# Hashtags the source attaches (underscores removed, lowercase) -> sub-field. +3 each.
TAG_TO_SUBFIELD = {
    "sales": "Sales", "marketing": "Marketing", "accounting": "Accounting", "finance": "Finance",
    "banking": "Banking", "humanresource": "HR", "humanresources": "HR", "hr": "HR", "recruitment": "HR",
    "logistics": "Logistics", "supplychain": "Procurement", "procurement": "Procurement",
    "administration": "Admin", "secretarial": "Secretary", "law": "Legal", "legal": "Legal", "ict": "ICT",
    "software": "Software", "engineering": "Engineering", "teaching": "Teaching", "nursing": "Nurse",
    "pharmacy": "Pharmacy", "laboratory": "Laboratory", "security": "Security", "driver": "Driver",
    "construction": "Construction", "hospitality": "Hospitality", "architecture": "Architecture",
    "design": "Design", "translation": "Translation", "research": "Research", "media": "Media",
    "customerservice": "CustomerService", "textile": "Textile", "garment": "Garment",
}

# Generic sub-fields lose to a more specific one in the same channel
WEAK_SUBFIELDS = ["Management", "Admin", "Engineering"]


# ---------------------------------------------------------------------------
# 9. POST DESIGN
# ---------------------------------------------------------------------------
CARD_ORIGINAL_QUOTE = False    # True = also keep the original post in a collapsed quote at the bottom
# Second row of buttons under every post, e.g. [("BUIWORK Hub", "https://t.me/buiwork_hub")] ; [] = none
EXTRA_BUTTONS = []


# ---------------------------------------------------------------------------
# 10. HUB FEED AND EXPIRY
# ---------------------------------------------------------------------------
# Every job is also posted in the Hub, with an extra "View similar jobs" button that opens the job's
# own field channel. Set HUB_CHAT = "" to turn the Hub feed off.
HUB_CHAT = "@buiwork_hub"
SIMILAR_BUTTON_TEXT = "View similar jobs"

# After the deadline (East Africa Time) a post is edited into a compact EXPIRED card.
EXPIRE_ENABLED = True
MAX_EDITS_PER_RUN = 40
SECONDS_BETWEEN_EDITS = 3.5

# Show Open Positions, Key Responsibilities and Requirements when the source has them (False = only About the Role)
CARD_SHOW_DETAILS = True
# Coloured buttons: Apply = green, View similar jobs = blue (needs a current Telegram app to show the colours)
BUTTON_COLORS = True
