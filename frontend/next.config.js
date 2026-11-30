/** @type {import('next').NextConfig} */
const nextConfig = {
  // Keep dev startup from cleaning production output in the shared .next folder.
  distDir: process.env.NODE_ENV === "development" ? ".next-dev" : ".next",
};

module.exports = nextConfig;
