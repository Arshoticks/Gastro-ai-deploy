const backendUrl = (process.env.API_URL || process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').trim().replace(/\/+$/, '');
const apiOrigin = new URL(backendUrl);
if (!['http:', 'https:'].includes(apiOrigin.protocol)) throw new Error('API_URL must be an HTTP(S) backend URL');

module.exports = {
  output: 'standalone',
  distDir: process.env.NEXT_BUILD_DIR || '.next',
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${backendUrl}/:path*` }];
  },
  images: {
    remotePatterns: [
      { protocol: 'https', hostname: 'images.unsplash.com' },
      { protocol: 'https', hostname: 'cdn.jsdelivr.net', pathname: '/gh/surhud004/Foodish@*/public/assets/images/**' },
      {
        protocol: apiOrigin.protocol.slice(0, -1),
        hostname: apiOrigin.hostname,
        port: apiOrigin.port,
        pathname: '/uploads/**',
      },
    ],
  },
};
