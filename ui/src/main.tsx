import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './app.css'
import App from './App.tsx'
import { BackendGate } from './components/app/BackendGate'
import { startTheme } from './lib/theme'

startTheme()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BackendGate>
      <App />
    </BackendGate>
  </StrictMode>,
)
