// Public configuration for NaijaPocket frontend.
// Secret API keys (ExchangeRate, FRED, MarketAux, Finnhub, Brevo, R2) are strictly protected on the backend.
window.NAIJAPOCKET_CONFIG = {
  SUPABASE_URL: "https://irswtrahxlilouxoxfoj.supabase.co",
  SUPABASE_ANON_KEY: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Imlyc3d0cmFoeGxpbG91eG94Zm9qIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTM4ODczNDksImV4cCI6MjEwOTQ2MzM0OX0.0alxTTnHtjSQim35p2EA8F6q7Y5aP-FGbxLquvq4lpI",
  API_BASE_URL: (typeof window !== 'undefined' && window.location && window.location.origin && window.location.origin.includes(':8000'))
    ? (window.location.origin + '/api')
    : 'http://127.0.0.1:8000/api'
};
