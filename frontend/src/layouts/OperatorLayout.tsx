import { Outlet } from 'react-router-dom'

export default function OperatorLayout() {
  return (
    <div className="flex flex-col h-screen bg-background">
      {/* Hush-style midnight header */}
      <header className="bg-primary text-primary-foreground px-4 py-6 text-center">
        <h1 className="text-3xl font-display italic">नमस्ते</h1>
        <p className="text-sm mt-2 opacity-90">आपका काम शुरू करें</p>
      </header>

      {/* Rounded sheet content */}
      <main className="flex-1 overflow-auto px-4 py-6 max-w-2xl mx-auto w-full">
        <div className="rounded-3xl bg-white p-6 shadow-md">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
