// Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
export default defineConfig({ plugins: [react()], server: { port: 5173 } })
