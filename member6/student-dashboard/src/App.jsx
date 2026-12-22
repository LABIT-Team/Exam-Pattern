import { useState } from 'react';
import data from './analytics-result.json';
import { annualRows, percent, sourceRows } from './dashboard-utils.js';
import './App.css';

const formatPercent = value => value === null ? '—' : `${value}%`;

function App() {
  const [metric, setMetric] = useState('questions');
  const [topicId, setTopicId] = useState('all');
  const [year, setYear] = useState('all');

  const coverage = percent(data.coverage.observed, data.coverage.syllabus_total);
  const annual = annualRows(data);
  const sources = sourceRows(data, topicId, year);
  const denominator = metric === 'questions'
    ? data.approved_question_count : data.published_paper_count;
  const selectedTopic = data.topics.find(t => t.topic_id === topicId);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">E</span>
          <div><strong>ExamPattern AI</strong><span>Student analytics</span></div>
        </div>
        <span className="data-badge"><span /> Synthetic demo data</span>
      </header>

      <main>
        <section className="page-heading">
          <div>
            <p className="course-id">COURSE · {data.course_id}</p>
            <h1>Historical exam patterns</h1>
            <p>Explore syllabus coverage and approved questions from published papers.</p>
          </div>
          <span className="period">{annual.length ? `${annual[0].year} – ${annual.at(-1).year}` : 'No published years'}</span>
        </section>

        <section className="metrics" aria-label="Course summary">
          <article className="metric"><p>Published papers</p><strong>{data.published_paper_count}</strong><span>Verified collection</span></article>
          <article className="metric"><p>Approved questions</p><strong>{data.approved_question_count}</strong><span>Unique question records</span></article>
          <article className="metric metric-accent"><p>Syllabus coverage</p><strong>{formatPercent(coverage)}</strong><span>{data.coverage.observed} of {data.coverage.syllabus_total} topics observed</span>
            <div className="coverage-track" aria-hidden="true"><span style={{ width: `${coverage ?? 0}%` }} /></div>
          </article>
        </section>

        <section className="analysis-grid">
          <article className="panel">
            <div className="panel-heading">
              <div><h2>Topic frequency</h2><p>{metric === 'questions' ? 'Share of all approved questions' : 'Share of published papers containing a topic'}</p></div>
              <div className="toggle" aria-label="Frequency metric">
                <button type="button" aria-pressed={metric === 'questions'} onClick={() => setMetric('questions')}>Questions</button>
                <button type="button" aria-pressed={metric === 'papers'} onClick={() => setMetric('papers')}>Papers</button>
              </div>
            </div>
            <div className="topic-list">
              {data.topics.length === 0 && <p className="empty">No syllabus topics available.</p>}
              {data.topics.map(topic => {
                const count = metric === 'questions' ? topic.question_count : topic.paper_count;
                const share = percent(count, denominator);
                return (
                  <button type="button" className={`topic-row ${topicId === topic.topic_id ? 'selected' : ''}`}
                    key={topic.topic_id} aria-pressed={topicId === topic.topic_id}
                    onClick={() => setTopicId(topicId === topic.topic_id ? 'all' : topic.topic_id)}>
                    <span className="topic-label"><strong>{topic.label}</strong><span>{count} / {denominator} · {formatPercent(share)}</span></span>
                    <span className="bar-track" aria-hidden="true"><span style={{ width: `${share ?? 0}%` }} /></span>
                    <span className="topic-meta">Latest: {topic.latest_year ?? 'Not observed'}</span>
                  </button>
                );
              })}
            </div>
            <p className="panel-note">Select a topic to inspect its question references below. Paper percentages can overlap.</p>
          </article>

          <article className="panel">
            <div className="panel-heading"><div><h2>Year-by-year activity</h2><p>Published papers and approved questions</p></div></div>
            {annual.length ? <div className="table-wrap"><table>
              <thead><tr><th>Year</th><th className="numeric">Papers</th><th className="numeric">Questions</th></tr></thead>
              <tbody>{annual.map(row => <tr key={row.year}><td>{row.year}</td><td className="numeric">{row.paperCount}</td><td className="numeric">{row.questionCount}</td></tr>)}</tbody>
            </table></div> : <p className="empty">No published papers.</p>}
            <div className="notice"><strong>Historical, not predictive</strong><p>These figures describe the available published papers. They do not predict future examination questions.</p></div>
          </article>
        </section>

        <section className="panel sources-panel">
          <div className="panel-heading filter-heading">
            <div><h2>Question references</h2><p>{sources.length} approved reference{sources.length === 1 ? '' : 's'}{selectedTopic ? ` · ${selectedTopic.label}` : ''}</p></div>
            <div className="filters">
              <label>Topic<select value={topicId} onChange={event => setTopicId(event.target.value)}><option value="all">All topics</option>{data.topics.map(topic => <option key={topic.topic_id} value={topic.topic_id}>{topic.label}</option>)}</select></label>
              <label>Year<select value={year} onChange={event => setYear(event.target.value)}><option value="all">All years</option>{annual.map(row => <option key={row.year} value={row.year}>{row.year}</option>)}</select></label>
              <button type="button" className="reset" onClick={() => { setTopicId('all'); setYear('all'); }}>Reset</button>
            </div>
          </div>
          {sources.length ? <div className="table-wrap"><table>
            <thead><tr><th>Topic</th><th>Paper</th><th>Year</th><th>Question ID</th><th>PDF page</th></tr></thead>
            <tbody>{sources.map(source => <tr key={JSON.stringify([source.paper_id, source.question_id])}>
              <td>{source.topicLabel}</td><td>{source.paper_id}</td><td>{source.year}</td><td>{source.question_id}</td><td>{source.page}</td>
            </tr>)}</tbody>
          </table></div> : <p className="empty">No approved questions match these filters.</p>}
          <p className="panel-note">References are identifiers from the synthetic data. Secure PDF links will be connected during team integration.</p>
        </section>
        <footer>ExamPattern AI · Team LABIT · Week 1 local prototype</footer>
      </main>
    </div>
  );
}

export default App;
