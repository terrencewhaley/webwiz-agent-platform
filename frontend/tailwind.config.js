/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Set per client at runtime (see ChatWidget): their brand color and a readable text color on it.
        accent: 'var(--ww-accent)',
        'on-accent': 'var(--ww-on-accent)',
      },
    },
  },
}
