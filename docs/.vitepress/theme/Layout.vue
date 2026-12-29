<script setup lang="ts">
import DefaultTheme from 'vitepress/theme'
import { useData, withBase } from 'vitepress'
import { onMounted } from 'vue'
import { redirectFor } from './redirects'

const { page, site } = useData()

// Forward addresses from the old site to their new pages.
onMounted(() => {
  if (!page.value.isNotFound) return
  const base = site.value.base
  const path = location.pathname.startsWith(base) ? location.pathname.slice(base.length) : location.pathname
  const target = redirectFor('/' + path)
  if (target && target !== '/' + path) {
    location.replace(withBase(target) + location.hash)
  }
})
</script>

<template>
  <DefaultTheme.Layout />
</template>
