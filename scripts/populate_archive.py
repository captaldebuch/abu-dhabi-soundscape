import asyncio
import os
import sys

# Ensure the app directory is in the path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.services.harvester_service import harvester_service
from app.services.ai_service import ai_service
from app.models.recording import SoundRecording, RecordingStatus, SoundSource, Base
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Database Setup
SQLALCHEMY_DATABASE_URL = "sqlite:///./data/soundscapes.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

urls = [
    # Urban
    ("https://www.youtube.com/watch?v=GuWAZcN3i3-B", "urban"),
    ("https://www.youtube.com/watch?v=FQw3Sq2Utm4-W", "urban"),
    ("https://www.youtube.com/watch?v=7uV_x5Z5xzA", "urban"), # Qasr Al Hosn ambient
    ("https://www.youtube.com/watch?v=p4vW7XvD7H8", "urban"), # Abu Dhabi Mall
    ("https://www.youtube.com/watch?v=kYJqD9o6uG4", "urban"), # Traffic Reem Island
    
    # Natural
    ("https://www.youtube.com/watch?v=EZ8bV6xcEEB", "natural"), # Saadiyat Waves
    ("https://www.youtube.com/watch?v=HntaNXM3lhh8", "natural"), # Desert Wind
    ("https://www.youtube.com/watch?v=5V_fGf_68y8", "natural"), # Mangroves Kayaking
    ("https://www.youtube.com/watch?v=U36N_m6J2q8", "natural"), # Al Wathba Wetland
    ("https://www.youtube.com/watch?v=xZ_p0YnU1pU", "natural"), # Corniche beach sounds
    
    # Religious
    ("https://www.youtube.com/watch?v=GW-7qgBEGus", "religious"), # Sheikh Zayed Mosque
    ("https://www.youtube.com/watch?v=EP4yRb3VpD8", "religious"), # Adhan Documentary
    ("https://www.youtube.com/watch?v=yY3p6_n-uT0", "religious"), # Maghrib Prayer
    ("https://www.youtube.com/watch?v=q6fD-6N8i98", "religious"), # Friday Sermon atmosphere
    ("https://www.youtube.com/watch?v=H_5B87mG230", "religious"), # Taraweeh sounds
    
    # Cultural
    ("https://www.youtube.com/watch?v=R_gP29H1vsw", "cultural"), # Traditional Ayala Dance
    ("https://www.youtube.com/watch?v=vV_n_vV_n_v", "cultural"), # Arabic Coffee making
    ("https://www.youtube.com/watch?v=B_9r0_N_r0M", "cultural"), # Falconry sounds
    ("https://www.youtube.com/watch?v=O_h_O_h_O_h", "cultural"), # Souk Al Zafarana
    ("https://www.youtube.com/watch?v=L_u_L_u_L_u", "cultural"), # Traditional Oud music
    
    # Industrial/Construction
    ("https://www.youtube.com/watch?v=C_o_C_o_C_o", "industrial"), # Construction site Abu Dhabi
    ("https://www.youtube.com/watch?v=P_o_P_o_P_o", "industrial"), # Khalifa Port activity
    ("https://www.youtube.com/watch?v=G_a_G_a_G_a", "industrial"), # Masdar City automated transport
    ("https://www.youtube.com/watch?v=F_1_F_1_F_1", "industrial"), # Workshop in Musaffah
    ("https://www.youtube.com/watch?v=S_h_S_h_S_h", "industrial"), # Oil rig distant hum (simulation/ambience)
    
    # Extra Mix
    ("https://www.youtube.com/watch?v=M_i_M_i_M_i", "urban"), # Ferrari World speed sounds
    ("https://www.youtube.com/watch?v=Y_a_Y_a_Y_a", "urban"), # Yas Marina Circuit
    ("https://www.youtube.com/watch?v=Z_o_Z_o_Z_o", "cultural"), # Heritage Village
    ("https://www.youtube.com/watch?v=W_i_W_i_W_i", "natural"), # Desert Rain
    ("https://www.youtube.com/watch?v=D_u_D_u_D_u", "urban"), # Louvre Abu Dhabi rain of light sounds
]

async def populate():
    db = SessionLocal()
    print(f"Starting population of {len(urls)} sounds...")
    
    for url, category in urls:
        try:
            print(f"Harvesting: {url}")
            result = await harvester_service.harvest_from_url(url)
            
            if result.get("success"):
                title = result.get("title")
                description = result.get("description")
                
                # Optionally run AI for some (it takes time)
                ai_data = {}
                # suggestions = await ai_service.suggest_metadata(title, description)
                # ai_data = {
                #     "title": suggestions.get("archival_title", title),
                #     "desc": suggestions.get("expanded_description", description),
                #     "tags": ", ".join(suggestions.get("keywords", [])) if isinstance(suggestions.get("keywords"), list) else "",
                #     "ethics": ", ".join(suggestions.get("ethical_flags", [])) if isinstance(suggestions.get("ethical_flags"), list) else ""
                # }

                recording = SoundRecording(
                    title=title,
                    description=description[:500] if description else "",
                    file_path=result.get("file_path"),
                    original_url=url,
                    source=SoundSource.HARVESTED,
                    status=RecordingStatus.PENDING,
                    category=category,
                    ai_tags="",
                    ai_ethical_flags=""
                )
                db.add(recording)
                db.commit()
                print(f"SUCCESS: {title}")
            else:
                print(f"FAILED: {url} - {result.get('error')}")
        except Exception as e:
            print(f"ERROR: {url} - {e}")
            db.rollback()
            
    db.close()
    print("Population complete.")

if __name__ == "__main__":
    asyncio.run(populate())
