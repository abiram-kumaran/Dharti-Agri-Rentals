import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import enMessages from '../i18n/en.json'
import hiMessages from '../i18n/hi.json'

export const resources = {
  en: {
    translation: enMessages,
  },
  hi: {
    translation: hiMessages,
  },
}

const savedLanguage = localStorage.getItem('dharti-language') || 'hi'

i18n.use(initReactI18next).init({
  resources,
  lng: savedLanguage,
  fallbackLng: 'en',
  ns: ['translation'],
  defaultNS: 'translation',
  interpolation: {
    escapeValue: false,
  },
})

export default i18n
