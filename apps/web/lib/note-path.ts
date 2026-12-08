function decodeRouteSegment(segment: string): string {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

export function decodeRoutePath(segments: string[]): string {
  return segments.map(decodeRouteSegment).join("/");
}

export function encodeNotePath(path: string): string {
  return path
    .split("/")
    .map((segment) => encodeURIComponent(segment))
    .join("/");
}

export function encodeRoutePath(segments: string[]): string {
  return segments
    .map((segment) => encodeURIComponent(decodeRouteSegment(segment)))
    .join("/");
}
