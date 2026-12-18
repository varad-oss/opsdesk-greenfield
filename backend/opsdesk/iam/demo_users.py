"""The agencies and users of contract §16.1, and `python -m opsdesk.iam.demo_users` to load only them.

This lets every machine sign in before M3's full scenario exists (M3-01). That scenario may reuse or replace
these values; both write the same ids.
"""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.core.config import get_settings
from opsdesk.core.scenario import AgencySeed, Scenario, SeedContext, UserSeed
from opsdesk.core.time import now
from opsdesk.iam.seed import seed

AGENCIES = [
    AgencySeed(
        id=f"agy_{code.lower()}",
        code=code,
        name=name,
        city=city,
        country=country,
        home_region=region,
        timezone=timezone,
    )
    for code, name, city, country, region, timezone in (
        ("MNS", "Monsoon Trails", "Mumbai", "India", "india", "Asia/Kolkata"),
        ("BNR", "Banyan Route Travels", "Bengaluru", "India", "india", "Asia/Kolkata"),
        ("FLC", "Falcon Crest Tours", "Dubai", "United Arab Emirates", "middle_east", "Asia/Dubai"),
        ("MRL", "Merlion Path Holidays", "Singapore", "Singapore", "southeast_asia", "Asia/Singapore"),
    )
]

USERS = [
    UserSeed(id=f"usr_{key}", email=email, display_name=name, role="agency_user", agency_id=agency)
    for key, email, name, agency in (
        ("priya_mns", "priya@monsoontrails.example", "Priya", "agy_mns"),
        ("arjun_bnr", "arjun@banyanroute.example", "Arjun", "agy_bnr"),
        ("layla_flc", "layla@falconcrest.example", "Layla", "agy_flc"),
        ("wei_mrl", "wei@merlionpath.example", "Wei", "agy_mrl"),
    )
] + [
    UserSeed(
        id="usr_anita",
        email="anita@tbo-ops.example",
        display_name="Anita",
        role="ops_agent",
        region="middle_east",
        skills=["hotel_cancellation", "waivers"],
        presence="online",
    ),
    UserSeed(
        id="usr_omar",
        email="omar@tbo-ops.example",
        display_name="Omar",
        role="ops_agent",
        region="middle_east",
        presence="offline",
    ),
    UserSeed(
        id="usr_rahul",
        email="rahul@tbo-ops.example",
        display_name="Rahul",
        role="ops_agent",
        region="india",
        presence="online",
    ),
    UserSeed(
        id="usr_mei",
        email="mei@tbo-ops.example",
        display_name="Mei",
        role="ops_agent",
        region="southeast_asia",
        presence="online",
    ),
    UserSeed(
        id="usr_kiran",
        email="kiran@tbo-ops.example",
        display_name="Kiran",
        role="ops_agent",
        skills=["refunds"],
        presence="online",
    ),
    UserSeed(
        id="usr_esha",
        email="esha@tbo-ops.example",
        display_name="Esha",
        role="escalation_manager",
        presence="online",
    ),
    UserSeed(
        id="usr_vikram", email="vikram@tbo-ops.example", display_name="Vikram", role="ops_lead", presence="online"
    ),
    UserSeed(id="usr_admin", email="admin@tbo-ops.example", display_name="Admin", role="admin"),
    UserSeed(
        id="usr_sup_azure",
        email="reservations@azurecreek.example",
        display_name="Azure Creek reservations",
        role="supplier",
        supplier_id="sup_azure_creek",
    ),
    UserSeed(
        id="usr_sup_lotus",
        email="reservations@lotusbay.example",
        display_name="Lotus Bay reservations",
        role="supplier",
        supplier_id="sup_lotus_bay",
    ),
]


async def load() -> None:
    scenario = Scenario(name="demo-users", t0=now(), agencies=AGENCIES, users=USERS)
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    async with AsyncSession(engine) as session, session.begin():
        await seed(SeedContext(session=session, now=scenario.t0), scenario)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(load())
    print(f"iam: {len(AGENCIES)} agencies and {len(USERS)} demo users are ready")
