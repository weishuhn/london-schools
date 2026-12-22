// Narrow proxy that lets the schools dashboard read Rightmove from the browser.
// It only serves the two lookups the page needs, never arbitrary URLs.

const SITE_ORIGIN = "https://weishuhn.github.io";
const LOCAL_ORIGIN = /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/;
const RIGHTMOVE = "https://www.rightmove.co.uk";

const POSTCODE = /^[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}$/;
// Rightmove answers 400 for radii outside its own list (0.75 and 2, for example).
const RADII = new Set(["0.25", "0.5", "1", "3", "5"]);
const MAX_INDEX = 240;

const POSTCODE_TTL = 30 * 24 * 60 * 60;
const SEARCH_TTL = 10 * 60;

class BadRequest extends Error {}

function readPostcode(params: URLSearchParams): string {
	const postcode = (params.get("postcode") ?? "").trim().toUpperCase();
	if (!POSTCODE.test(postcode)) throw new BadRequest("Invalid postcode");
	return postcode;
}

function readInteger(params: URLSearchParams, name: string, max: number): string | null {
	const value = params.get(name);
	if (value === null || value === "") return null;
	if (!/^\d{1,9}$/.test(value) || Number(value) > max) throw new BadRequest(`Invalid ${name}`);
	return value;
}

function fetchRightmove(url: string, ttl: number): Promise<Response> {
	return fetch(url, {
		cf: {
			cacheEverything: true,
			cacheTtlByStatus: { "200-299": ttl, "300-599": 0 },
		},
	} as RequestInit);
}

async function lookupPostcode(params: URLSearchParams): Promise<Response> {
	const slug = readPostcode(params).toLowerCase().replace(/ /g, "-");
	const upstream = await fetchRightmove(`${RIGHTMOVE}/house-prices/${slug}.html`, POSTCODE_TTL);
	if (upstream.status === 404) return Response.json({ error: "Postcode not found on Rightmove" }, { status: 404 });
	if (!upstream.ok) return upstreamError(upstream.status);

	const match = (await upstream.text()).match(/POSTCODE(?:\^|%5E)(\d+)/);
	if (!match) return Response.json({ error: "Postcode not found on Rightmove" }, { status: 404 });
	return Response.json(
		{ locationIdentifier: `POSTCODE^${match[1]}` },
		{ headers: { "Cache-Control": "public, max-age=86400" } },
	);
}

async function searchListings(params: URLSearchParams): Promise<Response> {
	const postcode = readPostcode(params);
	const locationIdentifier = params.get("locationIdentifier") ?? "";
	if (!/^POSTCODE\^\d{1,12}$/.test(locationIdentifier)) throw new BadRequest("Invalid locationIdentifier");
	const radius = params.get("radius") ?? "";
	if (!RADII.has(radius)) throw new BadRequest("Invalid radius");

	const query = new URLSearchParams({
		searchLocation: postcode,
		useLocationIdentifier: "true",
		locationIdentifier,
		radius,
		index: readInteger(params, "index", MAX_INDEX) ?? "0",
		sortType: "6",
		channel: "BUY",
	});
	for (const [name, max] of [["minBedrooms", 10], ["minPrice", 1e9], ["maxPrice", 1e9]] as const) {
		const value = readInteger(params, name, max);
		if (value !== null) query.set(name, value);
	}

	const upstream = await fetchRightmove(`${RIGHTMOVE}/api/property-search/listing/search?${query}`, SEARCH_TTL);
	if (!upstream.ok) return upstreamError(upstream.status);
	const data = (await upstream.json()) as { properties?: unknown[]; resultCount?: string };
	return Response.json(
		{ properties: data.properties ?? [], resultCount: data.resultCount ?? "0" },
		{ headers: { "Cache-Control": "public, max-age=300" } },
	);
}

function upstreamError(status: number): Response {
	return Response.json({ error: `Rightmove returned ${status}` }, { status: 502 });
}

async function route(request: Request): Promise<Response> {
	const url = new URL(request.url);
	try {
		if (url.pathname === "/postcode") return await lookupPostcode(url.searchParams);
		if (url.pathname === "/search") return await searchListings(url.searchParams);
		return Response.json({ error: "Not found" }, { status: 404 });
	} catch (error) {
		if (error instanceof BadRequest) return Response.json({ error: error.message }, { status: 400 });
		console.error("Rightmove request failed", error);
		return Response.json({ error: "Could not read Rightmove's response" }, { status: 502 });
	}
}

export default {
	async fetch(request: Request): Promise<Response> {
		const origin = request.headers.get("Origin") ?? "";
		if (origin !== SITE_ORIGIN && !LOCAL_ORIGIN.test(origin)) {
			return Response.json({ error: "Origin not allowed" }, { status: 403, headers: { Vary: "Origin" } });
		}
		if (request.method !== "GET") {
			return Response.json({ error: "Method not allowed" }, { status: 405, headers: { Allow: "GET" } });
		}

		const response = await route(request);
		response.headers.set("Access-Control-Allow-Origin", origin);
		response.headers.set("Vary", "Origin");
		return response;
	},
};
