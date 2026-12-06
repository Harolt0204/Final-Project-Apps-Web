import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router";
import { api, type Period, type Student, type TutorOption } from "../api";
import { useAuth } from "../auth";

/** Topic registration (FR-03). Students register their own thesis; admins choose the student. */
export default function RegisterThesisPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const isAdmin = user?.role === "admin";
  const isStudent = user?.role === "student";

  const [title, setTitle] = useState("");
  const [abstract, setAbstract] = useState("");
  const [studentId, setStudentId] = useState("");
  const [tutorId, setTutorId] = useState("");
  const [tutorOptions, setTutorOptions] = useState<TutorOption[] | null>(null);
  const [tutorError, setTutorError] = useState<string | null>(null);
  const [periodIds, setPeriodIds] = useState<number[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [periods, setPeriods] = useState<Period[]>([]);
  const [existing, setExisting] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (isAdmin) {
      api.people<Student>("students").then((all) => setStudents(all.filter((s) => !s.has_thesis)));
      api.periods().then(setPeriods);
    } else if (isStudent) {
      // A student who already registered goes back to the home dashboard.
      api.theses()
        .then((theses) => setExisting(theses[0]?.thesis_id ?? null))
        .catch((e: Error) => setError(e.message));
      api.tutorOptions().then(setTutorOptions).catch((e: Error) => setTutorError(e.message));
    }
  }, [isAdmin, isStudent]);

  if (user?.role === "professor") return <Navigate to="/theses" replace />;
  // A student's thesis lives on the home dashboard; admins go to the thesis page.
  if (existing) return <Navigate to="/" replace />;
  const back = isAdmin ? "/theses" : "/";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (isStudent && !tutorId) return;
    setBusy(true);
    setError(null);
    try {
      const thesis = await api.registerThesis({
        title,
        abstract: abstract || null,
        ...(isAdmin
          ? { student_id: Number(studentId), period_ids: periodIds }
          : { tutor_professor_id: Number(tutorId) }),
      });
      navigate(isAdmin ? `/theses/${thesis.thesis_id}` : "/");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  const togglePeriod = (id: number) =>
    setPeriodIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]));

  return (
    <section className="panel">
      <p className="breadcrumb">
        <Link to={back}>{isAdmin ? "Theses" : "Home"}</Link> › Register
      </p>
      <h1>Register thesis topic</h1>
      <p className="muted">
        The topic starts as <em>proposed</em>. {isAdmin ? "The student" : "You"} can edit it until it is approved.
      </p>
      <form className="form-grid" onSubmit={submit}>
        {isAdmin && (
          <label className="full">
            Student (only students without a thesis are listed)
            <select value={studentId} onChange={(e) => setStudentId(e.target.value)} required>
              <option value="">Select a student…</option>
              {students.map((s) => (
                <option key={s.student_id} value={s.student_id}>
                  {s.full_name} — {s.email}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="full">
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} minLength={5} maxLength={255} required />
        </label>
        <label className="full">
          Abstract
          <textarea value={abstract} onChange={(e) => setAbstract(e.target.value)} rows={6} maxLength={5000} />
        </label>
        {isStudent && (
          <>
            <label className="full">
              Main tutor (professors from your school)
              <select
                value={tutorId}
                onChange={(e) => setTutorId(e.target.value)}
                disabled={busy || !tutorOptions?.length}
                required
              >
                <option value="">
                  {tutorOptions === null && !tutorError ? "Loading professors…" : "Select a professor…"}
                </option>
                {tutorOptions?.map((professor) => (
                  <option key={professor.professor_id} value={professor.professor_id}>
                    {professor.full_name}
                  </option>
                ))}
              </select>
            </label>
            {tutorError && (
              <p className="notice notice-error full" role="alert">{tutorError}</p>
            )}
            {tutorOptions?.length === 0 && (
              <p className="notice notice-error full" role="status">
                There are no professors listed for your school. Contact coordination.
              </p>
            )}
          </>
        )}
        {isAdmin && periods.length > 0 && (
          <fieldset className="full fieldset">
            <legend>Academic periods (leave empty to use the period in course)</legend>
            {periods.map((p) => (
              <label key={p.period_id} className="checkbox">
                <input type="checkbox" checked={periodIds.includes(p.period_id)} onChange={() => togglePeriod(p.period_id)} />
                {p.name}
              </label>
            ))}
          </fieldset>
        )}
        {error && <p className="notice notice-error full">{error}</p>}
        <div className="actions full">
          <button type="submit" className="button" disabled={busy || (isStudent && !tutorId)}>
            Register topic
          </button>
          <Link to={back} className="button button-secondary">
            Cancel
          </Link>
        </div>
      </form>
    </section>
  );
}
