import asyncio
from app.services import weather_service


async def main():
    locations = ["shillong", "gangtok", "agartala"]

    for index, loc_id in enumerate(locations):
        print(f"\nFetching historical weather for: {loc_id}")

        try:
            result = await weather_service.historical(loc_id, 30)

            print("Location:", result["location"]["name"])
            print("Requested days:", result["requested_days"])
            print("Available days:", result["available_days"])
            print("Error:", result["error"])
            print("Note:", result["note"])

        except Exception as exc:
            print(f"Failed for {loc_id}: {type(exc).__name__}: {exc}")

        # Wait between requests to reduce rate-limit risk.
        if index < len(locations) - 1:
            await asyncio.sleep(15)


if __name__ == "__main__":
    asyncio.run(main())