import { useNavigate } from 'react-router-dom'

export default function NotFoundPage() {
  const navigate = useNavigate()

  return (
    <div className="flex flex-col items-center justify-center min-h-screen bg-background">
      <div className="text-center">
        <h1 className="text-6xl font-display font-bold text-primary mb-4">
          404
        </h1>
        <p className="text-xl text-foreground mb-8">Page not found</p>
        <button
          onClick={() => navigate(-1)}
          className="bg-primary text-primary-foreground px-6 py-2 rounded-lg hover:opacity-90"
        >
          Go back
        </button>
      </div>
    </div>
  )
}
