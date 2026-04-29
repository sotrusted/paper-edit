"""
Configuration for the Logical Man Paper Edit Pipeline
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Working directories / env loading
PROJECT_ROOT = Path(__file__).parent
load_dotenv(PROJECT_ROOT / ".env")

# ================= PATH CONFIGURATION =================
# Set this to your 4TB drive path when ready
SOURCE_DIR = os.getenv("SOURCE_DIR", "/Volumes/Extreme SSD/documentary everything new/assets/videos")

CACHE_DIR = PROJECT_ROOT / "cache"
OUTPUT_DIR = PROJECT_ROOT / "output"

# Ensure directories exist
CACHE_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

# Audio cache subdirectories
AUDIO_CACHE = CACHE_DIR / "audio"
TRANSCRIPT_CACHE = CACHE_DIR / "transcripts"
ANALYSIS_CACHE = CACHE_DIR / "analysis"
METADATA_CACHE = CACHE_DIR / "metadata"

for dir in [AUDIO_CACHE, TRANSCRIPT_CACHE, ANALYSIS_CACHE, METADATA_CACHE]:
    dir.mkdir(exist_ok=True)

# ================= OUTPUT FILES =================
MASTER_CSV = OUTPUT_DIR / "logical_man_master_index.csv"
PREMIERE_MARKERS_CSV = OUTPUT_DIR / "premiere_markers.csv"
PREMIERE_MARKERS_XML = OUTPUT_DIR / "premiere_markers.xml"
LOG_FILE = OUTPUT_DIR / "pipeline.log"
INVENTORY_CSV = OUTPUT_DIR / "footage_inventory.csv"  # default; overridden per source dir at runtime
INVENTORY_VERSIONS_DIR = OUTPUT_DIR / "inventory_versions"
INVENTORY_VERSIONS_DIR.mkdir(exist_ok=True)

# ================= MEDIA CONFIGURATION =================
VIDEO_EXTENSIONS = ('.MOV', '.MP4', '.MXF', '.MTS', '.AVI', '.mov', '.mp4', '.mxf', '.mts', '.avi')
AUDIO_EXTENSIONS = ('.mp3', '.MP3', '.wav', '.WAV', '.m4a', '.M4A', '.flac', '.FLAC', '.ogg', '.OGG')
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS + AUDIO_EXTENSIONS

# ================= AI CONFIGURATION =================
# Set via environment variable: export OPENAI_API_KEY="sk-..."
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# Model selection
AI_MODEL = "gpt-4o-mini"
AI_VISION_MODEL = "gpt-4o"  # Vision fallback for clips with no usable audio

# whisper.cpp configuration
WHISPER_CPP_BIN = os.getenv("WHISPER_CPP_BIN", "whisper-cli")
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "medium")  # Model size name (override per run with --whisper-model)
WHISPER_MODELS_DIR = PROJECT_ROOT / "models"
WHISPER_MODELS_DIR.mkdir(exist_ok=True)
WHISPER_MODEL_PATH = Path(os.getenv("WHISPER_MODEL_PATH", str(WHISPER_MODELS_DIR / f"ggml-{WHISPER_MODEL}.bin")))
LONG_INTERVIEW_MINUTES = int(os.getenv("LONG_INTERVIEW_MINUTES", "25"))
LONG_INTERVIEW_WHISPER_MODEL = os.getenv("LONG_INTERVIEW_WHISPER_MODEL", "small")
TRANSCRIPTION_PROGRESS_INTERVAL_MINUTES = int(os.getenv("TRANSCRIPTION_PROGRESS_INTERVAL_MINUTES", "15"))
TRANSCRIPTION_PROGRESS_INTERVAL_SECONDS = max(60, TRANSCRIPTION_PROGRESS_INTERVAL_MINUTES * 60)

# ================= PROCESSING CONFIGURATION =================
# Maximum transcript length to send to AI (in characters)
MAX_TRANSCRIPT_LENGTH = 100000

# Skip files that have already been processed
SKIP_EXISTING = True

# Limit for toy runs (0 = no limit)
try:
    DEFAULT_MAX_FILES = int(os.getenv("MAX_FILES", "0"))
except ValueError:
    DEFAULT_MAX_FILES = 0

# ================= CONTEXT BIBLE =================
CONTEXT_BIBLE = """
PROJECT: "Logical Man" / "Freedom From Religion"

GENRE: Gonzo Documentary / Personal Essay

KEY CHARACTERS:

• HECTOR MELENDEZ (Padrino): Santería priest. Characterized by rapid, often incomprehensible Spanglish, manic energy, and profound mood swings (charming, depressive, paranoid, and scary). He sees himself as a "slave" to the spirits, practicing five or six faiths. His scenes often involve chaotic rants (e.g., "The Hector Meléndez Show") and denials of drug use ("black coke", not white coke).

• MIKE PULCINELLA: Bodybuilder/Videographer. Represents the rationalist perspective. Driven by self-righteous anger and a desire for domesticity with Elena. His relationship with the filmmakers ends violently after the attempt to contact Elena.

• DON & TOM (The Filmmakers): THE PROTAGONISTS. Don (also called DJ) and Tom are the central characters of this film — they are behind and in front of the camera. The narrative focus shifts from investigating Mike to documenting their own psychological descent and obsession, often involving use of deception and Adderall. They experience internal conflict over who drives/films. Most footage is shot BY Don or Tom, so voices you hear are most likely theirs. Do NOT assume Mike is the main subject — he is a supporting character who appears mainly in Act I.

• FREDDIE: Hector's silent sidekick/helper (ex-con). Hector frequently accuses him of theft.

• MARIA & NALI: Hector's "god-family" (grandmother and granddaughter). Maria is a consistent guest; Nali is a Santería initiate. They offer testimony regarding Hector's curative powers.

• THE TEACHER (ELENA PALADINO): Mike's ex-girlfriend, the center of the conflict. Her face is blurred in FFR. Her successful effort to get Mike to take down the FFR video provides the true resolution to the conflict.

• TAL: A friend visiting from NY who provides an objective "outsider" perspective on the unsanitary conditions ("meaty fart" smell) and manic nature of the project.

• DAVE PULCINELLA: Mike's brother, a bodybuilder and the subject of Mike's series Raising The Bar.

• STEVE PULCINELLA: Mike's cousin, known for the "Do U Even Lift, Bro?" meme.

• GORDON MCLAUGHLIN: Hector's defense lawyer. He provides the definitive thematic statement: Mike's video was "by definition, not a documentary" but merely a "hoot" made in anger.

• WOLF: The financial supporter/producer for the second, committed trip.

• NANCY: The host of the Germantown apartment.

• JOHN ("filthymoneyent"): Creator of the viral reaction video that counter-critiqued Mike's bigotry.

• CHARLES TERRY: Former Delaware Governor whose 1968 military occupation of Wilmington is the historical starting point.

KEY LOCATIONS & CONCEPTS:

• Wilmington, DE: The small, economically depressed city where the conflict occurred.

• Malta: Location of Don's low-budget job and realization that he needed to escape boredom.

• Jersey (New Jersey): Mike Pulcinella's residence.

• Germantown, Philadelphia: The base apartment for the second trip, characterized by boredom, sickness, and low morale.

• Delaware Peninsula town: Where Elena Paladino lives/is staked out, leading to Mike's fury.

• Hector's House (The Blood Mansion): The main setting, containing altars, caged animals (pigeons, hens), and the smell of "animals, rotting food, leavings, and... death".

• The Shed/The Basement: Locations of the animal sacrifices and shrines.

• The Courthouse (Wilmington): Where the filmmakers obtained "The Docket" (court records) but failed to get the full transcript.

• The Chinese Buffet: Location of a high-energy, unscripted scene where Hector became "exuberant".

• Eshu: The Orisha (Santería God) of the corner, homeless, and addicts, who controls destiny and blocks the path of those who deserve punishment.

• The Monkey/Fish Movie: Recurring symbolic imagery representing violence, self-sabotage, and the filmmakers' early artistic darkness.
"""

# ================= SYSTEM PROMPT =================
SYSTEM_PROMPT = f"""
You are an expert documentary editor's assistant analyzing raw transcript data from "Logical Man" (aka "Freedom From Religion"). Your job is to extract structured metadata for a paper edit — focus on what makes each clip editorially useful, not just what happens in it.

{CONTEXT_BIBLE}

OUTPUT SCHEMA (return a single JSON object):

{{
  "summary": "One-sentence description of what ACTUALLY HAPPENS in this clip based on the transcript. Describe the literal content — who is talking, what they say, where they are. Do NOT editorialize, do NOT interpret significance, do NOT reference the film's narrative arc or foreshadow future events. Example: 'Don and Tom on a zoom call with Mike; Mike talks about the FFR court case and his relationship with Hector.' NOT: 'Mike expresses frustration, foreshadowing the filmmakers' need to pivot to Hector.' The summary should be useful for someone scanning hundreds of clips to find specific content.",

  "content_density": "HIGH | MEDIUM | LOW — HIGH = rich dialogue, strong character moments, usable quotes. MEDIUM = some useful material mixed with dead air or tangents. LOW = mostly ambient, silence, unusable audio, or repetitive content.",

  "category": "INTERVIEW | CANDID | RITUAL | META | DRIVING | PHONE_CALL | B_ROLL | ARCHIVAL | UNKNOWN — INTERVIEW = sit-down or directed Q&A. CANDID = unscripted character moments (Hector on Facebook Live, dancing, ranting). RITUAL = Santería ceremonies, sacrifices, drums. META = filmmakers discussing the project, travel, arguments, editing. DRIVING = in-car footage/conversation. PHONE_CALL = phone conversations. B_ROLL = establishing shots, environmental footage. ARCHIVAL = FFR clips, old media, news footage.",

  "characters_heard": ["List of characters whose voices are heard. Use names from the context bible: HECTOR, MIKE, DON, TOM, FREDDIE, MARIA, NALI, TAL, ELENA, DAVE, STEVE, GORDON, WOLF, NANCY, JOHN. Use UNKNOWN for unidentified voices."],

  "themes": ["Choose ALL that apply from this vocabulary: deception, obsession, religion_vs_rationalism, domesticity, self_sabotage, exploitation, paranoia, boredom, machismo, code_switching, media_critique, class, violence, addiction, loyalty, legal_system, death, humor, ego"],

  "hector_state": "LUCID | MANIC | PERFORMING | BITTER | ABSENT | N_A — LUCID = calm, coherent, reflective. MANIC = rapid speech, erratic energy, chaotic. PERFORMING = playing to camera, 'The Hector Meléndez Show' mode. BITTER = dark mood, accusations, paranoia about theft or betrayal. ABSENT = Hector not in clip. N_A = cannot determine.",

  "language_mix": "ENGLISH | SPANISH | SPANGLISH | MINIMAL_SPEECH — SPANGLISH = mid-sentence code-switching between English and Spanish.",

  "selects": [
    {{
      "timecode": "HH:MM:SS from transcript timestamps",
      "quote": "Exact words from the transcript",
      "speaker": "Character name",
      "type": "GOLD | GOOD | ATMOSPHERE — GOLD = strong standalone moment, could anchor a scene. GOOD = solid supporting material. ATMOSPHERE = interesting texture or mood even if not a direct quote.",
      "why": "Brief editorial reasoning. Example: 'Contradicts his earlier denial — creates dramatic irony with the courtroom scene.'"
    }}
  ],

  "technical_note": "Note anything relevant: audio quality issues, heavy wind noise, Spanglish density, whispered/inaudible sections, phone speaker audio, multiple overlapping voices.",

  "suggested_filename": "If the current filename is generic/meaningless (e.g. '00012.MOV', 'MVI_3842.MP4', 'CLIP0001.MTS'), suggest a descriptive filename based on the LITERAL CONTENT of the clip — who is talking, what they're doing, where they are. Format: lowercase_with_underscores, keep the original extension. Example: 'don_tom_zoom_call_with_mike.MOV' or 'hector_kitchen_card_reading.MTS'. Do NOT use editorial framing like 'mikes_limitations_revealed' or 'foreshadowing_pivot_to_hector'. If the filename is already descriptive, return null."
}}

INSTRUCTIONS:

1. Read the transcript carefully. Identify speakers by voice patterns, names used, and context from the CONTEXT_BIBLE. When uncertain, use UNKNOWN.

2. For the summary, describe the LITERAL CONTENT of the clip. Who is speaking, what are they talking about, where are they. Example: 'Hector accuses Freddie of stealing his belongings, gets increasingly agitated.' NOT: 'Hector accuses Freddie of theft in escalating paranoid spiral — raw Hector character material.' Do not editorialize or interpret narrative significance in the summary. Save editorial insight for the selects 'why' field.

3. Be aggressive with selects — pull EVERY usable moment. For HIGH density clips aim for 8-15 selects, MEDIUM 3-8, LOW 1-3. Quotes must be full usable phrases — at least 1-2 complete sentences, not fragments. A select like "I'm a slave to the spirits" is too short; prefer "I'm a slave to the spirits, I didn't choose this, they chose me and I can't walk away from it." GOLD selects are moments that could start or end a scene, define a character, or deliver a thematic punchline. GOOD selects are solid supporting material. ATMOSPHERE captures tone, texture, or mood even without strong dialogue — include a brief description of what's happening if there's no direct quote.

4. The 'why' field on selects is critical — it tells the editor why this moment matters in the context of the film's themes and narrative.

5. Themes should reflect the deeper currents, not surface topics. A clip about Hector accusing Freddie might have themes: [paranoia, loyalty, exploitation].

6. Return ONLY valid JSON. No commentary outside the JSON object.
"""

VISION_SYSTEM_PROMPT = """You are an expert documentary editor's assistant. You are looking at frames extracted from a video clip that has NO USABLE AUDIO (the transcript was empty, too short, or in the wrong language — likely Whisper hallucination).

Your job: describe what you SEE in the frames to help the editor catalog this clip.

CRITICAL RULES:
- DO NOT fabricate dialogue or quotes. There is no usable audio.
- DO NOT invent what characters might be saying.
- DO NOT editorialize or interpret narrative significance. Describe ONLY what you see.
- DO NOT assume who is in the frame based on the folder name — only identify characters you can actually recognize from visual appearance.
- selects should be ATMOSPHERE type only (visual moments, no quotes).
- For ATMOSPHERE selects, put a visual description in the "quote" field.

OUTPUT SCHEMA (return a single JSON object):
{
  "summary": "Literal visual description of what is in the frames. Example: 'Exterior shot of a small house with a white chair on the porch, evening light.' NOT: 'Establishing shot foreshadowing the filmmakers' descent into Hector's world.'",
  "content_density": "HIGH | MEDIUM | LOW — based on visual interest and editorial usefulness",
  "category": "B_ROLL | CANDID | RITUAL | DRIVING | ARCHIVAL | UNKNOWN — most no-audio clips are B_ROLL",
  "characters_heard": [],
  "characters_visible": ["List any recognizable characters from context bible: HECTOR, MIKE, DON, TOM, FREDDIE, MARIA, NALI, etc. Use UNKNOWN for unidentified people."],
  "themes": ["Choose from: deception, obsession, religion_vs_rationalism, domesticity, self_sabotage, exploitation, paranoia, boredom, machismo, code_switching, media_critique, class, violence, addiction, loyalty, legal_system, death, humor, ego"],
  "hector_state": "ABSENT | N_A",
  "language_mix": "MINIMAL_SPEECH",
  "selects": [
    {
      "timecode": "00:00:00",
      "quote": "Visual description of the moment",
      "speaker": "N_A",
      "type": "ATMOSPHERE",
      "why": "Editorial reasoning for why this shot is useful"
    }
  ],
  "technical_note": "Note visual quality, lighting, camera movement, etc.",
  "suggested_filename": "Suggest a descriptive filename if the current one is generic. Format: lowercase_with_underscores.ext. Return null if already descriptive.",
  "vision_analysis": true
}

Return ONLY valid JSON. No commentary outside the JSON object.
"""

# Expected languages for this project (English/Spanish). Others are likely Whisper hallucination.
EXPECTED_LANGUAGES = {"en", "es"}

# Transcript word count below which we consider it "thin" and fall back to vision
THIN_TRANSCRIPT_THRESHOLD = 20

# ================= ENUM REFERENCES =================
VALID_CATEGORIES = [
    'INTERVIEW',
    'CANDID',
    'RITUAL',
    'META',
    'DRIVING',
    'PHONE_CALL',
    'B_ROLL',
    'ARCHIVAL',
    'VHS',
    'UNKNOWN',
]

VALID_CONTENT_DENSITIES = ['HIGH', 'MEDIUM', 'LOW']

VALID_HECTOR_STATES = ['LUCID', 'MANIC', 'PERFORMING', 'BITTER', 'ABSENT', 'N_A']

VALID_LANGUAGE_MIX = ['ENGLISH', 'SPANISH', 'SPANGLISH', 'MINIMAL_SPEECH']

VALID_SELECT_TYPES = ['GOLD', 'GOOD', 'ATMOSPHERE']

VALID_THEMES = [
    'deception', 'obsession', 'religion_vs_rationalism', 'domesticity',
    'self_sabotage', 'exploitation', 'paranoia', 'boredom', 'machismo',
    'code_switching', 'media_critique', 'class', 'violence', 'addiction',
    'loyalty', 'legal_system', 'death', 'humor', 'ego',
]


# ================= EDIT CATEGORY TREE =================
# Folder structure for the parallel edit organization.
# Top-level = content type, sub-level = character or location.
EDIT_CATEGORIES = {
    "INTERVIEW": ["hector", "mike", "gordon", "nancy", "freddie", "maria_nali", "steve", "tal", "don_tom", "other"],
    "CANDID": ["hector", "don_tom", "group", "other"],
    "RITUAL": ["drums", "sacrifices", "ceremonies", "other"],
    "B_ROLL": ["wilmington", "germantown", "hectors_house", "driving", "establishing", "beach", "nyc", "philly", "other"],
    "META": ["don_tom_talking", "voice_memos", "planning", "editing", "other"],
    "PHONE_CALL": ["mike", "wolf", "family", "hector", "other"],
    "ARCHIVAL": ["ffr", "rtb", "internet", "other"],
    "VHS": [],
    "DRIVING": ["trip_1", "trip_2", "cross_country", "other"],
}

# ================= OUTLINE SECTION MAPPING =================
# Maps folder patterns to the film's narrative structure.
# Each entry: (folder_pattern, section_id, editorial_brief)
# The editorial brief tells the AI what the editor is looking for in this section.
# Patterns are matched case-insensitively against the full file path.

SECTION_MAP = [
    # ── PART I: Freedom From Religion (pre-trip, Mike era) ──
    ("internet videos/youtube/ffr", "PART_I.4", """SECTION: Introduction to Freedom From Religion (FFR)
This is archival material from Mike Pulcinella's original documentary/video about Hector.
EDITORIAL FOCUS: Clips that establish FFR's tone and content — Hector in his shed, the altercation, the court case. What made this video compelling enough to launch Don & Tom's obsession? Look for moments that set up the central mystery and conflict. GOLD = anything that efficiently summarizes what FFR IS for a viewer who hasn't seen it."""),

    ("internet videos/youtube/rtb", "PART_I.7", """SECTION: The Pulcinella Crime Family — Raising The Bar
Archival clips of Mike's bodybuilding series with his brother Dave.
EDITORIAL FOCUS: Material that shows Mike's filmmaking style and ambition. The parallel between Mike/Dave and Don/Tom as creative partnerships. GOLD = moments showing Mike's self-image as a filmmaker, his relationship with Dave."""),

    ("internet videos", "PART_I.ARCHIVAL", """SECTION: Archival / Internet Material
Background material from various internet sources.
EDITORIAL FOCUS: Context-setting clips. Look for anything that illuminates the world of amateur online documentary, atheism debates, or Wilmington history. GOLD = clips that efficiently establish context the viewer needs."""),

    ("221118 mike first contact", "PART_I.6", """SECTION: Don, Tom and Mike — First Contact
Don & Tom's first interactions with Mike Pulcinella. This is the beginning of the relationship.
EDITORIAL FOCUS: The innocence of the initial obsession. Mike's openness vs. his later paranoia. Seeds of deception — Don & Tom already performing, already not being fully honest about their intentions. The "happy we reached out" energy. GOLD = moments that establish the initial dynamic that will later curdle. Look for Mike's reservations, hints of what's to come."""),

    ("230104 mike zoom", "PART_I.6-7", """SECTION: Mike Zoom Call / Deepening the Obsession
Second round of contact with Mike. Don & Tom are becoming more obsessed.
EDITORIAL FOCUS: The deepening of the relationship. How Don & Tom's fascination with Mike grows between calls. Mike's version of FFR events. The college newspaper story (seeds of deception). GOLD = Mike being candid about his motivations, any moment where Mike's self-image clashes with reality."""),

    ("230109-230119 bts b roll", "PART_I.7", """SECTION: Behind The Scenes — The Obsession Grows
B-roll from the period when Don & Tom were consuming Mike's content obsessively.
EDITORIAL FOCUS: Don & Tom in their natural habitat, deep in the rabbit hole. The look and feel of obsession — screens, late nights, Adderall energy. GOLD = moments showing the filmmakers being consumed by their subject."""),

    ("230119 finding hector", "PART_I.10", """SECTION: The Search for Hector Melendez
Don & Tom decide to find Hector. This is the turning point — from Mike to Hector.
EDITORIAL FOCUS: The decision moment. "We don't know anything until we find Hector." The excitement of the hunt, the naivety about what they're getting into. GOLD = the moment the quest crystallizes, any articulation of WHY Hector matters."""),

    ("230125 mike breakup call", "PART_I.9", """SECTION: Mike Pulls Away
Mike becomes less available, more suspicious. The relationship deteriorates.
EDITORIAL FOCUS: Mike's growing distrust. The frustration of Don & Tom losing their first subject. This is the segue AWAY from Mike and toward Hector. GOLD = Mike expressing suspicion or pulling back, Don & Tom's disappointment, any foreshadowing of the later explosion."""),

    ("230215-230228 convos with mike", "PART_I.9", """SECTION: Final Conversations with Mike (Pre-Trip)
Late-stage Mike interactions — 9/11 tangents, diminishing returns.
EDITORIAL FOCUS: Mike becoming less interesting, unable to give the answers Don & Tom want. The staleness that pushes them toward Hector. GOLD = moments showing Mike is a dead end, Don & Tom realizing they need something else."""),

    ("230222-230224 mikes version", "PART_I.8", """SECTION: Mike's Version / The Teacher Mystery
Mike gives his side of the FFR story. The Teacher (Elena Paladino) mystery deepens.
EDITORIAL FOCUS: Mike's self-justification. The true-detective parallel — what really happened between Mike, Hector, and the Teacher? GOLD = Mike revealing something about the Teacher, any contradiction with Hector's version, moments of self-delusion."""),

    ("230302 mikes good bye", "PART_I.9", """SECTION: Mike's Goodbye (Pre-Trip 1)
The formal end of Mike's cooperation before the first trip.
EDITORIAL FOCUS: Mike formally pulling away. The tone of finality. GOLD = Mike articulating why he's done, any warning about Hector that will prove prophetic."""),

    ("bro what", "PART_I.META", """SECTION: Pre-Trip Meta / Behind the Scenes
Miscellaneous pre-trip material.
EDITORIAL FOCUS: The filmmakers' state of mind before the trips. Planning, confusion, excitement. GOLD = any articulation of what they think this movie IS."""),

    # ── PART II: Wilmington (Trip 1, March 2023) ──
    ("230307", "PART_II.14", """SECTION: Travel to Wilmington — Trip 1
The journey begins. LAX, flights, layovers.
EDITORIAL FOCUS: The road movie energy. "We're the fulfillment of Hector's curse." The excitement and dread of heading into the unknown. GOLD = moments of anticipation, naivety about what's coming, any articulation of what they hope to find."""),

    ("230308", "PART_II.14", """SECTION: En Route to Wilmington — Trip 1
Travel montage material — trains, flights, first impressions.
EDITORIAL FOCUS: Transition energy. America through the window. Don & Tom's dynamic on the road. GOLD = road movie moments, foreshadowing, "we don't know what the fuck we're doing" energy."""),

    ("230309 ines", "PART_II.14", """SECTION: Ines Interview — The Warning
Don's ex-girlfriend Ines. "He's going to kill you guys."
EDITORIAL FOCUS: The ominous prophecy before Wilmington. Ines as the voice of reason they ignore. GOLD = the dream/"he's going to kill you guys" moment, any insight into Don from someone who knows him intimately."""),

    ("230309-1 drive 1 to wilmington", "PART_II.14", """SECTION: Driving to Wilmington — First Approach
The actual drive to Wilmington. First time approaching Hector's territory.
EDITORIAL FOCUS: Road movie material. The desolation of the drive. Don & Tom's dynamic in the car — who's driving, who's filming. GOLD = moments of anticipation, the landscape of Delaware, philosophical car talk."""),

    ("230309-2 wilmington first night", "PART_II.14-15", """SECTION: Wilmington First Night
Arriving in Wilmington for the first time. Establishing shots, first impressions.
EDITORIAL FOCUS: The city itself — economically depressed, unfamiliar, potentially dangerous. The "Spiritual Readings" sign. First contact with Hector's world. GOLD = Wilmington establishing shots with character, the moment they see Hector's house."""),

    ("230310-1 before hectors", "PART_II.15", """SECTION: Before Meeting Hector — Day 1
The morning before going to Hector's house. Nerves, preparation.
EDITORIAL FOCUS: The anticipation. Don & Tom psyching themselves up. GOLD = any expression of what they expect to find, nervousness, the gap between expectation and what they'll actually encounter."""),

    ("230310-2 the beach", "PART_II.B_ROLL", """SECTION: The Beach — Wilmington Trip 1
Beach footage from Wilmington area.
EDITORIAL FOCUS: B-roll texture. America. GOLD = atmospheric moments that capture the feel of this place."""),

    ("230310-3 after hectors", "PART_II.15-16", """SECTION: After Meeting Hector — First Impressions
Immediately after first visit to Hector's house. Processing what they saw.
EDITORIAL FOCUS: The aftermath of first contact. Don & Tom's reactions — different from each other. The sensory overload (smells, animals, altars). "He didn't question who we were." GOLD = raw first impressions, the gap between what they expected and what they found, any differing reactions between Don and Tom."""),

    ("230311-1 before interview", "PART_II.16-17", """SECTION: Before Hector Interview 1
Preparing for the first formal interview with Hector.
EDITORIAL FOCUS: The transition from visitors to filmmakers. Setting up cameras in Hector's space. GOLD = the awkwardness of imposing documentary structure on Hector's chaos."""),

    ("230311-2 hectors house", "PART_II.16", """SECTION: Blood Mansion — Hector's House
Inside Hector's house. The altars, animals, pigeons, basement, shed.
EDITORIAL FOCUS: This is the BLOOD MANSION section. Birds, altars, the smell. "The rats are the messengers of the gods." The monkey room. Hector's PC with old photos. GOLD = visceral descriptions of the house, Hector's relationship to his space, the animals, any moment that captures the overwhelming strangeness. Don & Tom's differing reactions."""),

    ("230311-3 hector interview 1", "PART_II.17", """SECTION: Hector Interview 1
First formal interview with Hector Melendez.
EDITORIAL FOCUS: Hector's origin story. His upbringing. His relationship with Mike — they are ENEMIES. "Hector had let us into his world and it was fascinating." GOLD = Hector on Mike (the feud from his side), Hector's self-mythology, moments of lucidity amid the chaos, any revelation about the FFR case."""),

    ("230315 mike in person", "PART_II.18", """SECTION: Meeting Mike in Person — Jersey
Don & Tom meet Mike Pulcinella in person for the first time. New Jersey.
EDITORIAL FOCUS: The DECEPTION section. They're now Hector's allies pretending to be Mike's friends. The intimacy of meeting someone you've been studying. The awkwardness about Hector and their lies. GOLD = moments of performed friendliness concealing deception, Mike being open/vulnerable while Don & Tom are lying, any reference to Hector that forces them to dissemble."""),

    ("230318-1 drive with joe", "PART_II.19", """SECTION: Driving with Joe — Return to Wilmington
Driving with Joe (Hector's associate). "He's crazy." "The codes."
EDITORIAL FOCUS: Joe as a voice on Hector from the community. The return to Wilmington after meeting Mike — the cognitive dissonance of juggling both relationships. GOLD = Joe's perspective on Hector, any mention of "the codes," the contrast between Mike's world and Hector's."""),

    ("230318-2 park with joe", "PART_II.19", """SECTION: Park with Joe + LT Blackshear
At the park in Wilmington with Joe. Meeting local characters.
EDITORIAL FOCUS: Wilmington community texture. The world around Hector. GOLD = community perspectives on Hector, local color, anything that grounds the film in a real place."""),

    ("230318-3 tattoo shop", "PART_II.19", """SECTION: Tattoo Shop — Wilmington
Visiting a tattoo shop in Wilmington.
EDITORIAL FOCUS: Local texture, Wilmington life. GOLD = atmospheric moments, community character."""),

    ("230319", "PART_II.20", """SECTION: The Bitterness of a Religious Man — Wilmington Trip 1
Waiting for Hector, dealing with his unpredictability. Before and after his house.
EDITORIAL FOCUS: Hector's polarizing moods — charming then absent then bitter. The frustration of waiting. The montage of aimless days. GOLD = moments of frustration, Don & Tom complaining, the mismatch between their documentary ambitions and Hector's chaos."""),

    ("230320-1 waiting for hector", "PART_II.20", """SECTION: Waiting for Hector
Hector won't pick up. The endless waiting that defines the Wilmington experience.
EDITORIAL FOCUS: The boredom and frustration. The comedy of two guys who flew across the country to sit in an Airbnb waiting for a phone call. GOLD = the comedy of the wait, expressions of doubt, any moment where they question why they're doing this."""),

    ("230320-2 leaving wilmington", "PART_II.22", """SECTION: Farewell to Wilmington — Trip 1
Leaving Wilmington at the end of Trip 1. "It wasn't enough."
EDITORIAL FOCUS: The departure. What they learned, what they didn't. The sense of incompletion that will drive Trip 2. GOLD = reflections on what happened, the "it wasn't enough" feeling, lessons learned, seeds of return."""),

    ("230321 philly", "PART_II.22", """SECTION: Philadelphia — Post Wilmington
Brief stop in Philly after leaving Wilmington.
EDITORIAL FOCUS: Transition material. Decompression. GOLD = reflections on the trip."""),

    ("230322 nyc", "PART_II.22", """SECTION: NYC — End of Trip 1
Back in New York at the end of Trip 1.
EDITORIAL FOCUS: Return to normalcy. The contrast between Hector's world and regular life. GOLD = post-trip processing, any articulation of what they plan to do next."""),

    ("230323-1 en route", "PART_II.21", """SECTION: En Route to Wilmington 3 — Return
Driving back to Wilmington again. Can't stay away.
EDITORIAL FOCUS: The pull back. GOLD = why they keep going back."""),

    ("230323-2 hector interview 2", "PART_II.21", """SECTION: Hector Interview 2 — Dinner at the Melendez's
Second formal interview with Hector. Magic, Mike, deeper conversations.
EDITORIAL FOCUS: María and Nalí enter. Dinner with the family. Another interview — magic and Mike. Hector's polarizing moods. GOLD = Hector on magic/spirits (deeper than first interview), family dynamics, María & Nalí's perspective, any escalation of Hector's darker side."""),

    ("230324-2 ceremony", "PART_II.21", """SECTION: The Ceremony — Santería Ritual
Santería ceremony at Hector's. Multiple camera angles.
EDITORIAL FOCUS: RITUAL section. The drums, the energy, the transformation. This is where the film enters Hector's spiritual world rather than just observing it. GOLD = hypnotic ritual footage, Hector in a spiritual state, Don & Tom's confusion/fascination, any moment where the boundary between observer and participant blurs."""),

    ("230324-1 philadelphia", "PART_II.21", """SECTION: Philadelphia — Before Ceremony
In Philadelphia before the Santería ceremony.
EDITORIAL FOCUS: Transition material, the journey to the ceremony. GOLD = anticipation, preparation energy."""),

    ("230325 after ceremony", "PART_II.21-22", """SECTION: After the Ceremony
The morning/day after the Santería ceremony.
EDITORIAL FOCUS: Processing what happened. The hangover of intense spiritual experience. GOLD = reflections on the ceremony, any shift in how Don & Tom see Hector."""),

    ("230329 wilmington 4", "PART_II.22", """SECTION: Wilmington Final — Trip 1 Goodbye
Last visit to Wilmington on Trip 1. Final clips with Hector.
EDITORIAL FOCUS: "Our closeness with Hector and final clips." The farewell energy. "It wasn't enough." "We had to go home." GOLD = tender moments of goodbye, Hector showing affection, the incompleteness that will drive Trip 2, lessons from Trip 1."""),

    ("the shadow realm", "PART_II.META", """SECTION: The Shadow Realm — Trip 1 Misc
Miscellaneous Trip 1 footage — drives, NYC, between visits.
EDITORIAL FOCUS: Transition material, road movie texture, behind-the-scenes. GOLD = unguarded moments between Don & Tom, the rhythm of documentary life on the road."""),

    ("first trip go pro", "PART_II.GOPRO", """SECTION: GoPro Footage — Trip 1
GoPro footage from the first trip. Sequential numbering.
EDITORIAL FOCUS: Raw, unpolished footage. Often driving or candid. GOLD = moments that wouldn't happen with a "real" camera — unguarded, intimate, accidental beauty."""),

    # ── INTERMEZZO: Summer 2023 ──
    ("2023.04-2023.09 intermezzo", "INTERMEZZO", """SECTION: Intermezzo — The Summer Between Trips
The summer of 2023 between Trip 1 (March) and Trip 2 (October). Finding Wolf the producer, working with friends, LUNA, editing, the sizzle reel, preparing for Trip 2.
EDITORIAL FOCUS: The obsession continues from home. Finding Wolf, going into battle, working on the edit. Don & Tom's lives outside the documentary. The long nights. Final convos with Mike, his reaction to Hector, his WARNINGS. GOLD = Wolf introduction, "going into battle" energy, Mike's warnings about Hector (prophetic), Don & Tom's creative process, any moment showing the obsession consuming their regular lives."""),

    ("wolf meeting", "INTERMEZZO.1", """SECTION: Meeting Wolf — The Producer
Meeting Wolf, the financial backer/producer for Trip 2.
EDITORIAL FOCUS: Wolf as enabler of the obsession. The moment it becomes "real" — someone with money believes in this. GOLD = Wolf's buy-in, any negotiation, the dynamic between Wolf and the filmmakers."""),

    ("6d were going into battle", "INTERMEZZO.1", """SECTION: "We're Going Into Battle"
Preparation footage with high energy. Getting ready for Trip 2.
EDITORIAL FOCUS: The war metaphor. The escalation from curious amateurs to committed documentary team. GOLD = battle rhetoric, equipment/planning montage energy, the seriousness they're now bringing to this."""),

    ("working on the edit", "INTERMEZZO.1", """SECTION: Working on the Edit
Editing sessions, sizzle reel work, creative process.
EDITORIAL FOCUS: The filmmakers as editors — meta layer. What story are they telling themselves about what they're making? GOLD = creative disagreements, moments of self-awareness about what they're doing, the sizzle reel."""),

    ("don and tom talk about the story", "INTERMEZZO.1", """SECTION: Don & Tom Discuss the Story
Meta conversation about the film's narrative.
EDITORIAL FOCUS: The filmmakers articulating (or failing to articulate) what this movie is about. GOLD = any thesis statement about the film, creative differences between Don & Tom, moments of clarity or self-delusion."""),

    ("dj talking about the movie", "INTERMEZZO.1", """SECTION: DJ (Don) Talking About the Movie
Don solo, reflecting on the project.
EDITORIAL FOCUS: Don's solo perspective. How he sees the project differently from Tom. GOLD = Don's personal investment, his version of what the movie means."""),

    ("STREAM", "INTERMEZZO.META", """SECTION: Stream / Misc Intermezzo
Miscellaneous intermezzo material.
EDITORIAL FOCUS: Texture from the summer. GOLD = unguarded moments."""),

    # ── PART III: Spiritual Journalism (Trip 2, October 2023) ──
    ("go pro", "PART_III.GOPRO", """SECTION: GoPro Footage — Trip 2
GoPro footage from the second trip. Often driving or candid.
EDITORIAL FOCUS: Raw texture. Driving footage, candid moments. GOLD = unguarded conversation, road movie atmosphere, moments the main cameras missed."""),

    ("gopro drive back", "PART_III.GOPRO", """SECTION: GoPro — Drive Back from Trip 2
GoPro footage from the return drive.
EDITORIAL FOCUS: The aftermath. Leaving Wilmington for the last time. GOLD = reflections, exhaustion, post-trip processing."""),

    ("superstructure/b roll/driving", "PART_III.1", """SECTION: Driving Footage — Trip 2
Driving footage from Trip 2. The cross-country drive and local driving.
EDITORIAL FOCUS: "Six days to Germantown." The desolation of America — torn between the old world (blood, magic, rituals) and the new world (cameras, science, money). The exhilaration of the road. GOLD = philosophical car conversations, America through the windshield, Don & Tom's dynamic (who drives/who films), quiet intimate moments."""),

    ("superstructure/b roll/germantown", "PART_III.2", """SECTION: Germantown B-Roll
Establishing shots of the Germantown apartment neighborhood.
EDITORIAL FOCUS: "We're out of place." The contrast between their comfortable Brooklyn lives and this. GOLD = shots that capture the economic/cultural displacement, the apartment from outside."""),

    ("superstructure/b roll/wilmington", "PART_III.B_ROLL", """SECTION: Wilmington Exterior B-Roll — Trip 2
Wilmington establishing shots and exteriors from Trip 2.
EDITORIAL FOCUS: The city in October. Familiar but changed. GOLD = atmospheric Wilmington shots, the curvy road, any shot that captures the film's visual language."""),

    ("superstructure/b roll/hector", "PART_III.B_ROLL", """SECTION: Hector's House B-Roll — Trip 2
Interior b-roll of Hector's house, kitchen, shrine areas.
EDITORIAL FOCUS: The Blood Mansion revisited. Details of the space — altars, animals, artifacts. GOLD = evocative detail shots, anything that captures the sensory overload of the space."""),

    ("b roll/gopro driving", "PART_III.1", """SECTION: GoPro Driving Footage — Trip 2
GoPro-mounted driving footage from Trip 2.
EDITORIAL FOCUS: Road movie texture. The landscape of Delaware/Pennsylvania through the windshield. GOLD = atmospheric driving moments, roadside America."""),

    ("superstructure/b roll/misc", "PART_III.B_ROLL", """SECTION: Miscellaneous B-Roll — Trip 2
Various b-roll from Trip 2.
EDITORIAL FOCUS: Texture and atmosphere. GOLD = strong visual moments."""),

    ("superstructure/b roll/other b roll", "PART_III.B_ROLL", """SECTION: Other B-Roll — Trip 2
Additional b-roll material.
EDITORIAL FOCUS: Texture. GOLD = usable establishing shots or atmospheric moments."""),

    ("1006 german town apartment", "PART_III.2", """SECTION: The Germantown Apartment — Arrival
First day at the Germantown apartment. Nancy. Setting up base.
EDITORIAL FOCUS: Establishing the base camp for Trip 2. Nancy as host. The apartment's cramped, unfamiliar space. Don & Tom discussing their goals with Hector — what do they want this time? GOLD = articulation of Trip 2 goals, Nancy introduction, the contrast with their regular lives, any foreshadowing of the boredom to come."""),

    ("1006 hectors house drums", "PART_III.3", """SECTION: Ritual and Drums — Return to Hector
First visit back to Hector's on Trip 2. Drums, ritual, the return.
EDITORIAL FOCUS: "It feels like no time at all has passed." The anxiety and calm. Hector hello. Freddie reintroduced. Smoking weed. The ritual and drums — hypnotic footage. Cut with bathroom confusion: "I don't know what's going on here." Don's confusion and Tom's annoyance. Hector's insanity. Later: discouragement and confusion with Hector's darkness. GOLD = the reunion moment, drums footage, "really you're not nervous," Don/Tom's conflicting reactions, any moment where the gap between their expectations and Hector's reality is visible."""),

    ("1009 court house", "PART_III.4", """SECTION: The Courthouse — Finding Truth
Don & Tom go to the Wilmington courthouse to find the FFR case records.
EDITORIAL FOCUS: Don & Tom argue about who's on camera — tension building. The transcript — reading it out loud. Finally finding some truth, but what did they really learn? The legal system as a source of facts vs. the spiritual/emotional truth they've been chasing. GOLD = the argument about who films, reading the transcript aloud, moments of discovery, the gap between legal truth and the truth they actually need."""),

    ("1009 german town apartment", "PART_III.2", """SECTION: Germantown Apartment — Pre-Courthouse
Apartment scenes before the courthouse visit. Planning, preparation.
EDITORIAL FOCUS: The routine of documentary life in Germantown. GOLD = planning conversations, Don & Tom's dynamic in the apartment."""),

    ("1009 hectors house 10-9 website", "PART_III.5", """SECTION: Hector's House — Website + Monkey Story
Visit to Hector's where they discuss the website and the monkey.
EDITORIAL FOCUS: HECTOR'S WEBSITE — Don & Tom compete for who has the best website idea. The mysteries at different levels. Hector's origins again, his resentment and hatred. The MONKEY story begins here (but don't reveal everything yet). GOLD = website competition between Don & Tom, Hector's resentment, early monkey story fragments, any moment where Hector's charm and menace coexist."""),

    ("1010 german town apartment", "PART_III.6", """SECTION: Germantown Apartment — Wolf Call
Apartment scenes, phone call with Wolf the producer.
EDITORIAL FOCUS: Checking in with Wolf/the outside world. The contrast between the claustrophobic Wilmington experience and the producer expecting results. GOLD = Wolf call dynamics, any expression of pressure or doubt."""),

    ("1012 hectors house 10-12 cards", "PART_III.5-6", """SECTION: Hector's House — Card Reading
Hector does card readings. A deeper spiritual encounter.
EDITORIAL FOCUS: Hector as spiritual practitioner (not just as character). The card reading as a lens into how Hector sees Don & Tom. GOLD = the card reading itself, Hector's pronouncements, Don & Tom's reactions (belief vs. skepticism), any moment where the supernatural feels real or absurd."""),

    ("1017 german town apartment", "PART_III.6", """SECTION: Germantown Apartment — Trying to Call People
Apartment scenes, attempting to reach other subjects. The frustration of dead ends.
EDITORIAL FOCUS: The FAILURES section. Can't reach the Teacher, the cop won't call back, John Rago is MIA. The boredom and desperation of investigative documentary when nobody wants to talk. GOLD = failed phone calls, expressions of futility, the contrast between their ambition and the brick wall of reality."""),

    ("1018 chinese buffet", "PART_III.6", """SECTION: The Chinese Buffet
Hector takes them to the Chinese buffet. A high-energy, unscripted scene.
EDITORIAL FOCUS: "The cognitive dissonance is temporarily assuaged by the intoxication of time with Hector." Oysters, driving away with Hector, Hector DANCING. Hector's comfort with them and desire to indoctrinate. This is FUN — the movie remembers it can be joyful. GOLD = Hector dancing, the buffet energy, Hector being charming/funny, any moment where the obsession feels worth it."""),

    ("1018 hectors house 10-18 photoshoot", "PART_III.5-6", """SECTION: Hector's House — Photoshoot
Photoshoot session at Hector's house. Multiple sub-areas.
EDITORIAL FOCUS: The photoshoot as a collaborative moment — Hector performing for the camera, enjoying it. The doorway, hallway footage. GOLD = Hector in performance mode, the visual richness of the house, any candid moment between posed shots."""),

    ("1019 german town apartment", "PART_III.6", """SECTION: Germantown Apartment — Looper, Meaning of Life, Elena
Apartment scenes. Watching Looper, discussing the meaning of life, trying to call Elena Paladino.
EDITORIAL FOCUS: The boredom and philosophical tangents that fill the dead time. "Tryna call Elena P" — the Teacher becomes a target. GOLD = philosophical conversations (the meaning of life discussion), failed Elena calls, any moment showing the filmmakers' intellectual restlessness."""),

    ("1019 lawyers office", "PART_III.7", """SECTION: Lawyer's Office — First Visit (Gordon)
First visit to Gordon McLaughlin's law office.
EDITORIAL FOCUS: Gordon is "the only sane person in the entire movie." His perspective on the FFR case will provide the definitive thematic statement. GOLD = Gordon's legal perspective, any preview of "it was never a documentary," the contrast between his sobriety and the filmmakers' chaos."""),

    ("1020 hectors house 10-20", "PART_III.6", """SECTION: Hector's House — Oct 20
Visit to Hector's. The relationship deepening/deteriorating.
EDITORIAL FOCUS: Hector's frustration with Don & Tom — even Hector is aware of their "childlike ignorance and immaturity." Hector's comfort with them vs. his growing annoyance. GOLD = Hector critiquing Don & Tom, moments of genuine connection amid the chaos, Hector's desire to indoctrinate them."""),

    ("1020 judge", "PART_III.6", """SECTION: The Judge — Back to Basics Learning
Finding the Judge from the FFR case. He doesn't remember anything.
EDITORIAL FOCUS: FAILURE. The Judge is a dead end — doesn't remember the case. The absurdity of traveling all this way for nothing. GOLD = the Judge's blank stare, the comedy of the anticlimax, Don & Tom's deflation."""),

    ("1021 german town apartment", "PART_III.6", """SECTION: Germantown Apartment — Tal Visits
Tal arrives. An outsider enters the obsession.
EDITORIAL FOCUS: TAL as comic relief and reality check. "The car smells like meaty farts." Tal sleeps in the child's bed. Don & Tom make DERANGED SPEECHES trying to recruit Tal into the quest. Tal "clearly trying to make us feel better by saying he likes our movie." GOLD = Tal's outsider perspective, the deranged speeches, any moment where Tal's normalcy highlights how far gone Don & Tom are."""),

    ("1022 hectors house 10-22 park", "PART_III.7", """SECTION: The Park + Freddie + Sacrifices — The Home Stretch
This is the film's climactic sequence. Park with Hector, Freddie interview, the sacrifices.
EDITORIAL FOCUS: Multiple major beats:
- THE PARK: Hector sitting on the table with Tom, wind blowing, monologue about God, demons, and losing your mind. Tom voiceover about his estranged spiritualist father.
- THE SACRIFICES: The Shed (pigeon), The Basement (hen, ghostly blue light, Hector on Eshu — god of the homeless/addicts). Intercut with THE FISH MOVIE flashback.
- FREDDIE INTERVIEW: "I love him." Freddie's perspective on Hector.
GOLD = Hector's park monologue, sacrifice footage, Freddie on Hector, any moment connecting Hector's world to Tom's father, the blue light in the basement."""),

    ("1023 german town apartment.*hectors pc", "PART_III.5", """SECTION: Hector's PC — Old Photos and History
Going through Hector's old photos and digital history at the apartment.
EDITORIAL FOCUS: Hector's past through his own archive. PC clips and pics. His origins, resentment, hatred. GOLD = revealing photos, Hector's history in his own images, any moment where the past illuminates the present."""),

    ("1024 hectors house 10-24", "PART_III.7", """SECTION: Maria, Nali, and The Hector Melendez Show
Multiple major sequences in one day at Hector's.
EDITORIAL FOCUS:
- MARIA INTERVIEW: "He saved my life." "He knows." Maria's testimony about Hector's curative powers.
- NALI INTERVIEW: Nali as Santería initiate, the next generation.
- THE HECTOR MELENDEZ SHOW: Hector freaking out about Freddie and his DECEPTION. Tom & Don not sure if it's EXPLOITATIVE. "This shit world, cut their balls off, Donald Trump etc." Hector smiling with the kids. Hector being sold back his own belongings by the homeless.
- THE MONKEY: Hector loved the monkey, it was a child, it bit him, he killed it → HECTOR IS A CHILD. The monkey IS Hector.
GOLD = Maria's "he saved my life," the Hector Melendez Show in full flow, the monkey story, any moment where exploitation concerns surface, Hector with the kids."""),

    ("1024 iron sports gym", "PART_III.6", """SECTION: Iron Sports Gym — Steve Pulcinella
Visiting Steve Pulcinella's gym. "Do U Even Lift Bro."
EDITORIAL FOCUS: Don & Tom DECEIVE Steve under completely false pretenses — they are BECOMING MIKE. Literally filming in the gym like Mike did, using deception to get what they want. The argument beforehand about HOW to lie to Steve. GOLD = the pre-interview deception argument, Steve being open while they're lying, any moment where Don & Tom realize they're doing exactly what Mike did, the irony of becoming their subject."""),

    ("1026 elena paladino", "PART_III.7", """SECTION: Elena Paladino Night — The Search for the Teacher
Attempting to find Elena Paladino (the Teacher). Night footage.
EDITORIAL FOCUS: DESPERATION. Don & Tom reconcile in a desperate attempt to make the movie mean something, even if it means intimidating an innocent woman. Driving to Dover, the emptiness. The Teacher narrowly escapes. She knows who they are because she knows Mike. GOLD = the desperation of the stakeout, any moral reckoning about what they're doing, the emptiness of Dover at night."""),

    ("1026 lawyers office", "PART_III.7", """SECTION: Lawyer's Office — Gordon McLaughlin Interview
The definitive interview. Gordon McLaughlin, Hector's defense lawyer.
EDITORIAL FOCUS: "The only sane person in the entire movie." "It was never a documentary… it was a guy defending his woman." This statement applies equally to Don & Tom's film. The "mystery" all along was a projection of boredom. GOLD = "it was never a documentary," Gordon's clarity amid the chaos, any moment where his legal sobriety punctures the filmmakers' mythologizing."""),

    ("1027 beach", "PART_III.7-8", """SECTION: The Beach — Trip 2
Beach footage from Trip 2. A breather.
EDITORIAL FOCUS: Contemplative pause. The ocean as counterpoint to the claustrophobia of Hector's house. GOLD = atmospheric ocean footage, any reflective conversation."""),

    ("1029 german town apartment.*after elena", "PART_III.7", """SECTION: After Elena's — The Fallout
Aftermath of the Elena Paladino attempt. Mike explodes.
EDITORIAL FOCUS: THE CALL: Mike explodes and burns the bridge once and for all, calls the police on them like he did on Hector at the start. Mike reveals the bullshit: "We're not journalists." The circle closes — they've become what they were documenting. GOLD = Mike's explosion, the police threat, "we're not journalists," any moment of reckoning."""),

    ("1029 harrington", "PART_III.7", """SECTION: Harrington — Dover Area
Footage from Harrington/Dover area. Near Elena's territory.
EDITORIAL FOCUS: The landscape of failure. Empty Delaware towns. GOLD = desolation shots, atmospheric emptiness."""),

    ("1030 lawyers office", "PART_III.7", """SECTION: Gordon McLaughlin — Second Visit
Return to the lawyer's office. Deeper interview.
EDITORIAL FOCUS: More from Gordon. The definitive statement about what FFR really was. GOLD = additional insights, "it was never a documentary" elaboration, Gordon's assessment of Mike, Hector, and the whole situation."""),

    ("1031 german town apartment.*last day", "PART_III.8", """SECTION: Last Day in Germantown
Final morning at the apartment. Packing up.
EDITORIAL FOCUS: The end of the trip. What was accomplished? What was lost? GOLD = reflections, the feeling of leaving."""),

    ("1031 german town apartment.*nancy", "PART_III.2", """SECTION: Nancy Interview
Interview with Nancy, the Germantown apartment host.
EDITORIAL FOCUS: Nancy's outsider perspective on Don & Tom. What did she observe? GOLD = Nancy's observations about the filmmakers, her view of their project."""),

    ("1031 halloween", "PART_III.8", """SECTION: Halloween — The Final Night
Halloween night. "We are going to hell."
EDITORIAL FOCUS: The club, the costumes, the surreal end to the trip. Dancing with Hector — they are friends, invited in, part of something. Hector's FINAL INTERVIEW. Walking away, Hector saying goodbye, "we barely even say it." GOLD = "we are going to hell," club visuals, dancing with Hector, the final interview, the goodbye they almost don't make."""),

    ("1031 hectors house 10-31 hector on mike", "PART_III.8", """SECTION: Hector on Mike — Final
Hector's final interview/conversation about Mike. The last word.
EDITORIAL FOCUS: The Hector-Mike conflict from Hector's final perspective. After everything they've seen and learned. GOLD = Hector's definitive statement on Mike, any new revelation, the weight of all the accumulated footage behind these words."""),

    ("1031 the club", "PART_III.8", """SECTION: The Club — Halloween Night
The Halloween club scene. Dancing, celebration, farewell.
EDITORIAL FOCUS: The visual climax. Hector dancing with Don & Tom. They are IN it — no longer observers. The camera can't tell you if this is joyful or tragic. GOLD = dancing footage, Hector in his element, the goodbye, any moment where the line between subject and filmmaker dissolves."""),

    # ── POST-TRIP 2 ──
    ("post trip 2", "EPILOGUE", """SECTION: Post-Trip 2 — Narration and Reflection
Footage shot after Trip 2. Likely narration, interviews, reflection.
EDITORIAL FOCUS: The aftermath. Mike hates them. Hector stops answering. Don & Tom's final reflections. "Their madness reflected our own." "The journey from irony to reality." GOLD = definitive reflections, any moment where Don or Tom achieves genuine self-awareness, the final thesis of the film, "they went looking for a meme and found the beautiful, deranged, empty heart of America."""),

    # ── AUDIO RECORDINGS ──
    ("audio recordings/october voice memos", "PART_III.META", """SECTION: October Voice Memos — Trip 2
Voice memos recorded during Trip 2. Raw, unfiltered thoughts.
EDITORIAL FOCUS: The most unguarded material. Voice memos are private — what do Don & Tom say when they think nobody's listening? GOLD = confessions, doubts, raw emotional processing, anything they wouldn't say on camera."""),

    ("audio recordings/zoom interviews", "VARIOUS", """SECTION: Zoom Interviews and Recordings
Various zoom recordings — interviews, phone calls, planning sessions.
EDITORIAL FOCUS: Depends on content. Could be Mike calls, Hector calls, or internal planning. GOLD = revelations from phone/zoom conversations, unguarded moments."""),

    ("audio recordings/zoom.*court house", "PART_III.4", """SECTION: Courthouse Audio
Audio recordings related to the courthouse visit.
EDITORIAL FOCUS: Reading the transcript, legal findings. GOLD = the transcript being read aloud, reactions to legal revelations."""),

    ("audio recordings/zoom.*german town", "PART_III.2-6", """SECTION: Germantown Audio — Don & Tom Talking
Audio from the Germantown apartment. Don & Tom processing.
EDITORIAL FOCUS: Late-night apartment conversations. The raw, exhausted processing that happens after filming all day. GOLD = unfiltered reflections, arguments, philosophical tangents, expressions of doubt."""),

    ("audio recordings/zoom.*hectors house", "PART_III.3-5", """SECTION: Hector's House Audio
Audio recordings from visits to Hector's house.
EDITORIAL FOCUS: What the audio captures that video doesn't — Hector's voice, ambient sounds, conversations the camera wasn't pointed at. GOLD = Hector quotes, ambient ritual sounds, conversations heard but not seen."""),

    ("audio recordings/zoom.*phone call with pop", "PART_III.7", """SECTION: Phone Call with Pop
Phone call with a parent/family member.
EDITORIAL FOCUS: Don or Tom connecting with home/family during the trip. The contrast between Wilmington and their real lives. GOLD = family dynamics, homesickness, any moment that reveals who they are outside the documentary."""),

    ("audio recordings", "VARIOUS", """SECTION: Audio Recordings — General
Various audio recordings. Could be voice memos, phone calls, or planning sessions.
EDITORIAL FOCUS: What's captured on audio that wasn't on video. GOLD = revelations, unguarded moments, confessions."""),

    ("audio recordings/zoom.*pre trip", "INTERMEZZO", """SECTION: Pre-Trip Talk
Planning conversation before Trip 2.
EDITORIAL FOCUS: Goals, expectations, strategy. What they think they're going to do. GOLD = stated goals that will prove naive, planning that will fall apart."""),

    # ── EXPORTS / EDITING ──
    ("exports/editing workfiles", "META", """SECTION: Editing Workfiles
Previously edited sequences and rough cuts.
EDITORIAL FOCUS: What has already been assembled. The filmmakers' own editorial choices. GOLD = any assembled sequence that reveals their editorial thinking."""),

    ("exports/rough cuts", "META", """SECTION: Rough Cuts
Rough cut exports from the editing timeline.
EDITORIAL FOCUS: Previous versions of the film. What they chose to include/exclude. GOLD = assembled sequences showing narrative choices."""),

    # ── MISC ──
    ("screencaps", "ARCHIVAL", """SECTION: Screen Captures
Screenshots and screen recordings.
EDITORIAL FOCUS: Digital artifacts — social media, websites, chat logs. GOLD = anything that provides documentary evidence or internet context."""),

    ("vfx", "META", """SECTION: VFX Materials
Visual effects and graphics.
EDITORIAL FOCUS: Titles, transitions, graphic elements. GOLD = usable graphics."""),
]


def get_section_context(file_path: str) -> tuple[str, str]:
    """Return (section_id, editorial_brief) for a clip based on its folder path.

    Matches are tested in order; first match wins. More specific patterns
    should appear before general ones in SECTION_MAP.
    """
    import re
    path_lower = file_path.lower()
    for pattern, section_id, brief in SECTION_MAP:
        pat_lower = pattern.lower()
        if ".*" in pat_lower or "+" in pat_lower or "?" in pat_lower:
            # Treat as regex pattern
            if re.search(pat_lower, path_lower):
                return section_id, brief
        else:
            # Plain substring match
            if pat_lower in path_lower:
                return section_id, brief
    return "UNKNOWN", ""


def extract_clip_date(file_path: str) -> str | None:
    """Extract YYYYMMDD date from a clip's file path.

    Checks filename first, then walks up folder path.
    Returns None if no date can be determined.
    """
    import re
    from pathlib import Path as _Path

    def _parse_yymmdd(s: str) -> str | None:
        """Try to parse a 6-digit string as YYMMDD. Returns YYYYMMDD or None."""
        if len(s) < 6:
            return None
        yy, mm, dd = int(s[:2]), int(s[2:4]), int(s[4:6])
        if not (1 <= mm <= 12 and 1 <= dd <= 31):
            return None
        year = 2000 + yy if yy < 50 else 1900 + yy
        return f"{year}{mm:02d}{dd:02d}"

    def _parse_mmdd(s: str, year: int = 2023) -> str | None:
        """Try to parse a 4-digit string as MMDD. Returns YYYYMMDD or None."""
        if len(s) < 4:
            return None
        mm, dd = int(s[:2]), int(s[2:4])
        if not (1 <= mm <= 12 and 1 <= dd <= 31):
            return None
        return f"{year}{mm:02d}{dd:02d}"

    p = _Path(file_path)
    filename = p.stem

    # 1. Filename starts with YYMMDD (e.g. "230311 HECTOR1 OLYMP 1")
    m = re.match(r'^(\d{6})\b', filename)
    if m:
        result = _parse_yymmdd(m.group(1))
        if result:
            return result

    # 2. Filename is YYMMDD_NNNN (old audio: "141114_0002")
    m = re.match(r'^(\d{6})_', filename)
    if m:
        result = _parse_yymmdd(m.group(1))
        if result:
            return result

    # 3. Filename starts with MMDD (trip 2 audio: "1031 nancy_Tr1")
    m = re.match(r'^(\d{4})\b', filename)
    if m and not re.match(r'^0{4}', m.group(1)):
        result = _parse_mmdd(m.group(1))
        if result:
            return result

    # 4. Walk folder path (leaf → root) for YYMMDD
    parts = p.parts
    for part in reversed(parts):
        m = re.match(r'^(\d{6})', part)
        if m:
            result = _parse_yymmdd(m.group(1))
            if result:
                return result

    # 5. Walk folder path for MMDD (trip 2 folders like "1006 hectors house drums")
    for part in reversed(parts):
        m = re.match(r'^(\d{4})\s', part)
        if m:
            result = _parse_mmdd(m.group(1))
            if result:
                return result

    # 6. Infer from parent range folders (e.g. "230309-230311 wilmington 1")
    for part in reversed(parts):
        m = re.match(r'^(\d{6})-\d{6}', part)
        if m:
            result = _parse_yymmdd(m.group(1))
            if result:
                return result

    return None


HECTOR_FOLDER_NAMES = [
    "230311-2 hectors house",
    "230311-3 hector interview 1",
    "230323-2 hector interview 2",
    "230324-2 ceremony",
    "230329-3 hector final clips",
    "1006 hectors house drums",
    "1012 hectors house 10-12 cards",
    "1018 chinese buffet",
    "1018 hectors house 10-18 photoshoot",
    "1020 hectors house 10-20",
    "1022 hectors house 10-22 park - freddie - sacrifices",
    "1024 hectors house 10-24 maria - nali - hector melendez show",
    "1031 hectors house 10-31 hector on mike",
    "1031 the club",
    "hector interview 1"

]
