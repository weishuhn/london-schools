import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import worker from "../src/index.ts";

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

function stubRightmove(response: () => Response): string[] {
	const calls: string[] = [];
	globalThis.fetch = (async (url: string) => { calls.push(String(url)); return response(); }) as typeof fetch;
	return calls;
}
const get = (path: string, origin = "https://weishuhn.github.io") =>
	worker.fetch(new Request(`https://proxy.test${path}`, { headers: { Origin: origin } }));
const SEARCH = "/search?postcode=W6+9LP&locationIdentifier=POSTCODE%5E921967";

test("rejects other origins without calling Rightmove", async () => {
	const calls = stubRightmove(() => new Response(""));
	for (const origin of ["https://evil.example", "https://weishuhn.github.io.evil.example", "http://localhost.evil.example", ""]) {
		assert.equal((await get("/postcode?postcode=W6+9LP", origin)).status, 403);
	}
	assert.equal(calls.length, 0);
});

test("resolves a postcode through the canonical lowercase URL", async () => {
	const calls = stubRightmove(() => new Response('<a href="?locationIdentifier=POSTCODE^921967">'));
	const response = await get("/postcode?postcode=W6+9LP");
	assert.deepEqual(await response.json(), { locationIdentifier: "POSTCODE^921967" });
	assert.equal(response.headers.get("Access-Control-Allow-Origin"), "https://weishuhn.github.io");
	assert.equal(calls[0], "https://www.rightmove.co.uk/house-prices/w6-9lp.html");
});

test("reports missing postcodes and upstream failures as errors with CORS headers", async () => {
	stubRightmove(() => new Response("no id here"));
	assert.equal((await get("/postcode?postcode=W6+9LP")).status, 404);
	stubRightmove(() => new Response("blocked", { status: 403 }));
	const blocked = await get("/postcode?postcode=W6+9LP");
	assert.equal(blocked.status, 502);
	assert.equal(blocked.headers.get("Access-Control-Allow-Origin"), "https://weishuhn.github.io");
	stubRightmove(() => new Response("<html>challenge</html>"));
	assert.equal((await get(`${SEARCH}&radius=1`)).status, 502);
});

test("rejects invalid parameters without calling Rightmove", async () => {
	const calls = stubRightmove(() => new Response(""));
	for (const path of [
		"/postcode?postcode=../../admin", `${SEARCH}&radius=0.75`, `${SEARCH}&radius=1&index=9999`,
		`${SEARCH}&radius=1&minPrice=-1`, "/search?postcode=W6+9LP&locationIdentifier=REGION%5E1&radius=1",
	]) assert.equal((await get(path)).status, 400, path);
	assert.equal((await get("/https://example.com")).status, 404);
	assert.equal(calls.length, 0);
});

test("forwards search filters and drops unknown parameters", async () => {
	const calls = stubRightmove(() => Response.json({ properties: [{ id: 1 }], resultCount: "1", other: true }));
	const response = await get(`${SEARCH}&radius=3&index=24&minBedrooms=4&minPrice=&channel=RENT`);
	assert.deepEqual(await response.json(), { properties: [{ id: 1 }], resultCount: "1" });
	const query = new URL(calls[0]).searchParams;
	assert.deepEqual([query.get("radius"), query.get("index"), query.get("minBedrooms")], ["3", "24", "4"]);
	assert.equal(query.get("channel"), "BUY");
	assert.equal(query.has("minPrice"), false);
});
