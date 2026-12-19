import { createContentLoader } from 'vitepress'

// Every post in docs/user/news/ (the glob is relative to srcDir), newest first.
// A post is a page with `date` in its front matter; the index page has none.
export interface Post {
  title: string
  url: string
  date: string
  summary: string
}

declare const data: Post[]
export { data }

export default createContentLoader('news/*.md', {
  transform: (pages) =>
    pages
      .filter((page) => page.frontmatter.date)
      .map((page) => ({
        title: page.frontmatter.title,
        url: page.url,
        // YAML reads `2026-11-08` as a Date at UTC midnight; keep just the day.
        date: new Date(page.frontmatter.date).toISOString().slice(0, 10),
        summary: page.frontmatter.summary,
      }))
      .sort((a, b) => b.date.localeCompare(a.date)),
})
