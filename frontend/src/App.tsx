import { Link, Route, Routes } from 'react-router-dom'
import { RequireAuth } from './RequireAuth'
import { useAuth } from './authContext'
import Approvals from './pages/Approvals'
import Chat from './pages/Chat'
import Conversations from './pages/Conversations'
import Login from './pages/Login'

function Nav() {
  const { me, logout } = useAuth()
  if (!me) return null
  return (
    <nav>
      <Link to="/">Conversations</Link>
      {me.role !== 'customer' && <Link to="/approvals">Approvals</Link>}
      <button onClick={logout}>Sign out ({me.role})</button>
    </nav>
  )
}

export default function App() {
  return (
    <>
      <Nav />
      <main>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<RequireAuth />}>
            <Route path="/" element={<Conversations />} />
            <Route path="/c/:id" element={<Chat />} />
          </Route>
          <Route element={<RequireAuth roles={['agent', 'admin']} />}>
            <Route path="/approvals" element={<Approvals />} />
          </Route>
        </Routes>
      </main>
    </>
  )
}
