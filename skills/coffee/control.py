import asyncio
import json
import os
from pathlib import Path
from typing import Any

import aiohttp

from aioecam.cloud.api import AylaCloud
from aioecam.cloud.link import CloudLink
from aioecam.cloud.region import load_region
from aioecam.device import EcamDevice
from aioecam.ecam.profile import load_profile

DEFAULT_CONFIG = Path("~/.config/aioecam.json")


class CafeMachine:

    def __init__(self, config_path: Path | str = DEFAULT_CONFIG, region: str = "eu"):
        self.config_path = Path(config_path).expanduser()
        self.region = region

    def _read(self) -> dict[str, Any]:
        if not self.config_path.exists():
            raise RuntimeError(
                f"{self.config_path} not found, run "
                "`python -m aioecam onboard --email <you> --save`"
            )
        data = json.loads(self.config_path.read_text())
        for key in ("dsn", "refresh_token"):
            if not data.get(key):
                raise RuntimeError(
                    f"{self.config_path}: missing {key}, run "
                    "`python -m aioecam onboard --email <you> --save`"
                )
        return data

    def _persist(self, token: str) -> None:
        data = json.loads(self.config_path.read_text())
        if data.get("refresh_token") == token:
            return
        data["refresh_token"] = token
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.config_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2)
        os.chmod(self.config_path, 0o600)

    async def _run(self, action):
        cfg = self._read()
        profile = load_profile(cfg.get("profile") or "ecam61x")

        async with aiohttp.ClientSession() as http:
            cloud = AylaCloud(
                http,
                load_region(self.region),
                cfg["refresh_token"],
                on_refresh_token=self._persist,
            )
            link = CloudLink(
                cloud,
                dsn=cfg["dsn"],
                device_ip=cfg.get("device_ip"),
                watch=[profile.monitor_property, profile.properties["data_response"]],
            )
            ecam = EcamDevice(link, profile)
            link.start()
            try:
                await link.wait_active(20)
                await ecam.keep_cloud_session()
                return await action(ecam)
            finally:
                await link.close()

    async def power_on(self):
        return await self._run(lambda e: e.power_on())

    async def power_off(self):
        return await self._run(lambda e: e.power_off())

    async def brew(self, beverage: str):
        return await self._run(lambda e: e.brew(beverage))

    async def stop(self):
        return await self._run(lambda e: e.stop())

    async def status(self):
        return await self._run(lambda e: e.refresh())


if __name__ == "__main__":
    async def _main() -> None:
        cafe_machine = CafeMachine()
        print(await cafe_machine.status())

    asyncio.run(_main())
