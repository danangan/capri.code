import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './landing.css'
import { GetStartedPage } from './GetStartedPage'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <GetStartedPage />
  </StrictMode>,
)
