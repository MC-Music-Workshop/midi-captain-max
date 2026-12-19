<script setup lang="ts">
import { withBase } from 'vitepress'
import { data as posts } from './news.data'
</script>

<template>
  <ul class="news-list">
    <li v-for="post in posts" :key="post.url">
      <time :datetime="post.date">
        {{ new Date(post.date).toLocaleDateString('en-US', { dateStyle: 'long', timeZone: 'UTC' }) }}
      </time>
      <a :href="withBase(post.url)">{{ post.title }}</a>
      <p>{{ post.summary }}</p>
    </li>
  </ul>
</template>
