<script setup lang="ts">
import { useData } from 'vitepress'

const { frontmatter, page } = useData()
</script>

<template>
  <time
    v-if="page.relativePath.startsWith('news/') && frontmatter.date"
    class="post-date"
    :datetime="new Date(frontmatter.date).toISOString().slice(0, 10)"
  >
    {{ new Date(frontmatter.date).toLocaleDateString('en-US', { dateStyle: 'long', timeZone: 'UTC' }) }}
  </time>
</template>
