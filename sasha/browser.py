import asyncio
import ipaddress
import os
import socket
from urllib.parse import urljoin, urlsplit
from urllib.request import ProxyHandler, build_opener

from .config import bundle_dir
from .downloads import NoRedirects, source_name


def public_origin(url: str) -> str:
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or parts.netloc != parts.hostname or "." not in parts.hostname):
        raise ValueError("Use a public HTTPS page without credentials or a custom port.")
    try:
        resolved = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("The authorized page could not be resolved.") from exc
    if not resolved or any(not ipaddress.ip_address(address[4][0]).is_global for address in resolved):
        raise ValueError("The source resolves outside the public network.")
    return f"https://{parts.hostname}"


def read_page(url: str) -> str:
    with build_opener(ProxyHandler({}), NoRedirects()).open(url, timeout=8) as response:
        if response.headers.get_content_type() != "text/html":
            raise ValueError("The selected page did not return HTML.")
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("The selected page exceeds 1 MB.")
        return raw.decode(response.headers.get_content_charset() or "utf-8", errors="replace")


async def links_from_page(url: str, *, demo_origin: str | None = None) -> tuple[str, list[str]]:
    from playwright.async_api import async_playwright

    if demo_origin is None:
        origin = await asyncio.to_thread(public_origin, url)
    else:
        parts = urlsplit(url)
        if f"{parts.scheme}://{parts.netloc}" != demo_origin or parts.hostname != "127.0.0.1":
            raise ValueError("Select the local fixture origin.")
        origin = demo_origin
    markup = await asyncio.to_thread(read_page, url)
    packaged = bundle_dir()
    if packaged:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(packaged / "browser")
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel=None if packaged else "msedge",
                                                   headless=True, chromium_sandbox=True)
        try:
            context = await browser.new_context(java_script_enabled=False, service_workers="block",
                                                accept_downloads=False)
            try:
                await context.route("**/*", lambda route: route.abort())
                page = await context.new_page()
                await page.set_content('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'">'
                                       + markup, timeout=8000, wait_until="domcontentloaded")
                hrefs = await page.locator("a[href]").evaluate_all(
                    "(elements) => elements.slice(0, 1000).map(e => e.getAttribute('href'))"
                )
            finally:
                await context.close()
        finally:
            await browser.close()

    links = []
    for href in hrefs:
        if not href or len(href) > 2000:
            continue
        target = urljoin(url, href).split("#", 1)[0]
        try:
            name = source_name(target, origin)
        except ValueError:
            continue
        if not any(source_name(existing, origin).casefold() == name.casefold() for existing in links):
            links.append(target)
        if len(links) == 32:
            break
    return origin, links
