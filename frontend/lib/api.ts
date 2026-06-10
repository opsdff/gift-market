export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ||
  'https://determinably-educational-avianna.ngrok-free.dev';

const NGROK_HEADERS = {
  'ngrok-skip-browser-warning': 'true',
};

export function apiFetch(url: string, init: RequestInit = {}): Promise<Response> {
  return fetch(url, {
    ...init,
    headers: {
      ...NGROK_HEADERS,
      ...(init.headers as Record<string, string> | undefined),
    },
  });
}
