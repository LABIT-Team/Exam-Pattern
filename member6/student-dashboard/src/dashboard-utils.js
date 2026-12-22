export function percent(numerator, denominator) {
  if (!denominator) return null;
  return Math.round((numerator / denominator) * 100);
}

export function annualRows(data) {
  const counts = new Map();
  for (const topic of data.topics) {
    for (const row of topic.questions_by_year) {
      counts.set(row.year, (counts.get(row.year) || 0) + row.count);
    }
  }
  return data.papers_by_year.map(({ year, count }) => ({
    year,
    paperCount: count,
    questionCount: counts.get(year) || 0,
  }));
}

export function sourceRows(data, topicId = 'all', year = 'all') {
  return data.topics
    .filter(topic => topicId === 'all' || topic.topic_id === topicId)
    .flatMap(topic => topic.sources.map(source => ({
      ...source, topicId: topic.topic_id, topicLabel: topic.label,
    })))
    .filter(source => year === 'all' || String(source.year) === String(year))
    .sort((a, b) => b.year - a.year || a.paper_id.localeCompare(b.paper_id) ||
      a.page - b.page || a.question_id.localeCompare(b.question_id));
}
