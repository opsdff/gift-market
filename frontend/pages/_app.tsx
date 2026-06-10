import type { AppProps } from 'next/app';
import Head from 'next/head';
import '../styles/globals.css';
import Layout from '../components/Layout';
import { TonConnectUIProvider } from '@tonconnect/ui-react';

const TONCONNECT_MANIFEST_URL =
  process.env.NEXT_PUBLIC_TONCONNECT_MANIFEST_URL ||
  'https://frontend-liard-nine-43.vercel.app/tonconnect-manifest.json';

export default function MyApp({ Component, pageProps }: AppProps) {
  return (
    <TonConnectUIProvider manifestUrl={TONCONNECT_MANIFEST_URL}>
      <Head>
        <title>Holie Market 🕳️</title>
      </Head>
      <Layout>
        <Component {...pageProps} />
      </Layout>
    </TonConnectUIProvider>
  );
}
