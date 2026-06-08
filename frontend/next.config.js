/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Allow Telegram Mini App connections
  async headers() {
    return [
      {
        source: '/(.*)',
        headers: [
          { key: 'Content-Security-Policy', value: "frame-ancestors https://*.telegram.org https://telegram.org;" },
        ],
      },
    ];
  },
};

module.exports = nextConfig;